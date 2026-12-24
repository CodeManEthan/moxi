"""The one committer: stage named paths, let a prepare step drop some, commit them alone,
push, and leave a doctor record whoever called.

`commit(spec)` runs one pass and never raises; every outcome is a `CommitResult`. A pass
has three parts under one lock, the lock file `<common git dir>/moxi-repo/lock`, shared by
every committer on that repo:

- the commit part: settle the repo's debt to the work tree's index, cadence, what
  changed, what to leave out, stage, prepare, the git hooks, commit, land;
- the push part, which runs on every pass that holds the lock, whatever the commit part
  returned, so a failed push is retried by the first pass after `push_backoff_s`;
- the record part: the repo's state file, then the doctor records, then the sweep.

Only a `busy` pass, which never took the lock, skips the push and record parts. A failure
in the commit part ends it `error`, and a failure in the push part is a `push_error`;
either way the record part runs.

The commit part works from one base, the commit `HEAD` names when it starts (none on an
unborn branch), and stages in an index of its own, `<own dir>/index.<pid>.<n>`: a copy of
the work tree's index with the base's tree read into it. Every git it runs on that index,
and every git hook, gets `own_index_env`, so none runs automatic maintenance. What changed,
what others staged, what it stages, what prepare drops and what the hooks leave are all
read against the base. It runs the hooks `git commit` runs (pre-commit, prepare-commit-msg,
commit-msg) with `git hook run`, sharing `COMMIT_TIMEOUT`; a path a hook takes back to the
base is left out as "dropped by a git hook". It makes the commit with `commit-tree` on the
base and lands it with one `update-ref --stdin` transaction from the base, so it lands
only when the branch hasn't moved: when it has, the commit is thrown away and the pass
starts again once from the new `HEAD`, then ends `index-busy`. Before landing it waits up
to `catchup.INDEX_WAIT_S` for git's index lock to be free (held: `index-busy`, nothing
landed). While the landing transaction holds the branch's ref lock it writes the debt
(`OWED` in the state file: the commit, its parent, the ref, the spec, and the work tree
whose index it is owed to, by its top and git dir), and only then
commits the transaction; when the debt can't be written the transaction is aborted. After
landing, `catchup.pay` catches the work tree's index up with the commit and the debt is
cleared; then post-commit runs with that index and git's upkeep (`maintenance run
--auto`) runs. When git's index lock stays held, the pass still ends `committed`, its
line says the index is owed, and the spec's commit record opens.

Every pass that holds the lock, a throttled one too, first settles a debt it finds
(`catchup.settle`: due once the ref holds the commit, cleared once the pass held the ref's
lock itself and found it absent) and pays it to the index of the work tree the debt
names, whichever linked work tree of the repo the pass runs in, releasing in the same hold
any `stranded` record an older committer left when that work tree is the pass's own. A
debt whose work tree is gone is cleared. When it can't, the pass ends `index-busy` and
commits nothing. The work tree's index is never written but by that catch-up, so a pass that ends
any other way leaves it as it found it.

A changed path whose folder in the work tree, read from the top down with `lstat`, is now
a link (or a junction) is taken out of the own index with `update-index --force-remove`
and named, `removed from the index: its folder <folder> is now a link`. Nothing is done to
it on disk, and nothing is read through the link; the commit holds it as removed, and the
link itself is staged as any new path. A folder that is missing or can't be read is no
link, and the top of the work tree is never checked: a plain deletion goes as any other.
The spec's state keeps each such folder (`behind_link`) with the first `NAMED` of those
paths and their count while the folder is still a link, and the doctor shows it.

The rest is staged in batches, each at most `ADD_BATCH_PATHS` paths and `ADD_BATCH_BYTES`
bytes and each `git add` under `ADD_BATCH_TIMEOUT_S`. A batch that runs out of time is left
out, each path named with that reason, and the lock a stopped git leaves beside the own
index is removed; the batches before it stay staged. A pass stages at most
`ADD_PASS_PATHS` paths and starts no batch after `ADD_PASS_S`; what is left waits for the
next pass, which the line says. A batch git refuses (a path deleted since status read it)
is tried again once status has been read again; on that second try a batch git still
refuses is halved until the paths it refuses are found, each named with git's reason, in
at most `ADD_SPLIT_CALLS` adds a pass, past which a piece is left out whole. When no batch
could be staged, the pass ends `error`.

Every path the committer hands git is literal by its own form (`:(literal)<path>`), or a
name `update-index --stdin` reads as it is. A list
of changed paths goes on stdin (`--pathspec-from-file=- --pathspec-file-nul`); the only
paths in argv are the spec's own, at most 64 paths and 8 KiB. Every call goes through
`git()` with a clean environment: the committer sets no pathspec variable and passes no
global pathspec option, and removes the ones a caller set, so the git hooks it runs read
pathspecs as git does by default.

The git calls of a pass (`own` marks a call on the own index):

| step | call |
|---|---|
| before the lock | `rev-parse --path-format=absolute --git-common-dir --show-toplevel --git-dir` |
| settle | with a debt: `catchup.settle`'s calls, then the catch-up's (`catchup`) |
| cadence | `log --all -1 --basic-regexp --author=<anchored> --format=%ct` |
| base | `rev-parse -q --verify HEAD^{commit}` (on an unborn branch, `hash-object -t tree --stdin` for the empty tree); `symbolic-ref -q HEAD` |
| dirty | `status --porcelain -z --untracked-files=all --no-renames -- <spec paths>` |
| staged before | `diff-index --cached --raw -z --no-renames <base> -- <spec paths>` |
| own index | `read-tree -m <base>` (`read-tree --empty` on an unborn branch), own |
| stage | paths behind a link: `update-index --force-remove -z --stdin`, own; per batch, `add --all --pathspec-from-file=- --pathspec-file-nul`, own |
| ours | `diff-index --cached --raw -z -M <base> -- <spec paths>`, own |
| drop | `reset -q <base> --pathspec-from-file=- --pathspec-file-nul` (`rm --cached -q --ignore-unmatch` on an unborn branch), then the `diff-index` again to verify, own |
| message | `interpret-trailers --in-place --no-divider --trailer k=v... <file>`; `config --get commit.cleanup`; `stripspace [--strip-comments]` |
| hooks | `hook run --ignore-missing pre-commit`, own; `diff-index --cached --raw -z --no-renames <base>`, own; `write-tree`, own; `hook run --ignore-missing prepare-commit-msg -- <file> message` and `commit-msg -- <file>`, own |
| commit | `commit-tree <tree> [-p <base>] -F <file>`; `symbolic-ref -q HEAD`; `update-ref -m <reflog message> --stdin` (`start`, `update <ref> <commit> <base or zero id>`, `prepare`, `commit`); `diff-tree -r --raw -z --no-renames <base> <commit>` |
| after | the catch-up's calls (`catchup`); `hook run --ignore-missing post-commit`; `-c maintenance.autoDetach=false -c gc.autoDetach=false maintenance run --auto --quiet` |
| push | `symbolic-ref -q HEAD`; `remote`; per branch `rev-parse -q --verify refs/heads/<b>`, `rev-list --count refs/remotes/<r>/<b>..refs/heads/<b>`, `rev-parse -q --verify refs/remotes/<r>/<b>`, `rev-list --reverse --first-parent --ancestry-path <base>..refs/heads/<b>`, `push -q <r> <piece>:refs/heads/<b>` with `LC_ALL=C` and `GIT_TRACE2_EVENT` (before it, `config --get core.sshCommand`); after a failed push, `ls-remote <r> refs/heads/<b>`, `merge-base --is-ancestor` of its sha and the branch, and of the piece and its sha, `update-ref refs/remotes/<r>/<b> <its sha> <base>` when the remote moved, and for a piece too big `rev-list --count` of it and of the next; after a piece short of the tip, `rev-list --count` of what it sent and of what is left |

The push part keeps, per branch, the sha its last successful push sent. A branch whose
remote-tracking ref is missing (a push-only remote) reads as not ahead while
`refs/heads/<b>` is still that sha, so it is pushed once per new commit, not every pass.

A branch ahead of its remote-tracking ref goes up in pieces, one per branch per pass. The
candidates are the commits on its first-parent line that descend from the tracking ref,
oldest first, each a fast-forward from it; the piece is the candidate the spec's state
entry's `push_step` names (its `step`, counted in candidates), or the tip when it names
none. A piece short of the tip is pushed as `<sha>:refs/heads/<b>`, the tip as
`refs/heads/<b>:refs/heads/<b>`. With no candidates (no tracking ref, or one that is not
an ancestor of the branch) the push is the whole branch. A branch level with its remote
drops its step.

A push that fails is judged against the remote's tip as `ls-remote` gives it, never against
the tracking ref alone. When that tip is a commit on the branch other than the tracking
ref's, the tracking ref moves there. A remote that holds the piece, or more, took the push;
one that moved short of it lets the next pass push from there; neither is a failure. A
push that ran out of time or whose connection broke, while the remote answered and still
sits where it was, was too big: a piece of several candidates halves the step, and one
that can't be cut (one candidate, or the whole branch) doubles its limit (`slow`), from
`PUSH_TIMEOUT` up to `MAX_PUSH_TIMEOUT`. That failure is written for the backoff and the
doctor's warn row and opens no record, unless the piece can't be cut and timed out at
`MAX_PUSH_TIMEOUT`; that record gives the command to push the branch once by hand. A
remote that doesn't answer `ls-remote`, and any other failure, opens the push record as
before, with the step and `slow` unchanged. A push that exits 0 in under
half of `PUSH_TIMEOUT` doubles the step, and one in under half the next lower limit takes
one off `slow`. A push the pre-push hook refused is read as the hook's refusal, and one
that ran out of time while the hook ran as the hook running past the limit; the push's
trace2 events, written to `<common git dir>/moxi-repo/push-trace` while it runs, say how
the hook ended. They also say whether the push was started: `git()` starts none when git
doesn't answer the read of the user's ssh before it. That failure says so, asks the remote
nothing, and opens the push record with the step and `slow` unchanged.

The push set is the branch HEAD is on, each branch with a failed push in the state
entry, and each branch with a piece size, so a branch keeps going up in pieces after HEAD
leaves it. `CommitResult.pushed` names the branches a pass left level with their remote;
a piece short of the tip goes in `pushed_part`.
"""

from __future__ import annotations

import contextlib
import itertools
import json
import os
import re
import shutil
import stat
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

from moxi import times

from moxi_repo import _records, catchup
from moxi_repo.run import COMMITTER_ENV, quote_arg
from moxi_repo.gitrun import (DEFAULT_TIMEOUT, Change, GitFailed, RefTransaction, changes,
                              empty_tree, git, head_commit, literal_pathspec, own_index_env,
                              paths_problem, zero_id)

#: Where the committer keeps its lock, state file and message file, in the common git dir.
OWN_DIR = "moxi-repo"
LOCK = "lock"
STATE = "state.json"
MESSAGE = "message"
#: The state file's key for the repo's debt to the work tree's index.
OWED = "owed"
#: A pass's own index file is `<own dir>/index.<pid>.<n>`.
OWN_INDEX = "index"
#: The trace2 events of the push that runs, read for how its pre-push hook ended.
TRACE = "push-trace"
#: The git config section prefix of a saved spec: `[moxi-repo "spec.<name>"]`.
SPEC_PREFIX = "moxi-repo.spec."

STATUSES = ("committed", "clean", "throttled", "busy", "index-busy", "refused", "error")
#: A pass that saw something it can judge: its record part writes or clears the commit
#: record. `throttled`, `busy` and `index-busy` passes leave it as it was, except that
#: one whose push printed lines writes them into it, and git's index lock held for
#: `STALE_INDEX_PASSES` passes in a row is written there too.
CONCLUSIVE = ("committed", "clean", "refused", "error")
#: This many `index-busy` passes in a row, and git's `index.lock` is reported as stale.
STALE_INDEX_PASSES = 5
COMMIT_TIMEOUT = 300.0
PUSH_TIMEOUT = 120.0
#: How many times the limit of a push that can't be cut doubles, at most: from
#: `PUSH_TIMEOUT` up to `MAX_PUSH_TIMEOUT`.
MAX_SLOW = 4
MAX_PUSH_TIMEOUT = PUSH_TIMEOUT * 2 ** MAX_SLOW
#: How many left-out or unjudged paths a result's line names before "and N more".
NAMED = 5
#: A batch of `git add` holds at most this many paths, and this many bytes of files (one
#: file over it is a batch of its own); each add runs under `ADD_BATCH_TIMEOUT_S`.
ADD_BATCH_PATHS = 1000
ADD_BATCH_BYTES = 64 * 1024 * 1024
ADD_BATCH_TIMEOUT_S = DEFAULT_TIMEOUT
#: A pass stages at most this many paths, and starts no batch this many seconds after its
#: first; the rest waits for the next pass.
ADD_PASS_PATHS = 10_000
ADD_PASS_S = 120.0
#: The most adds a pass spends halving the batches git refuses.
ADD_SPLIT_CALLS = 32
#: The longest `Spec.doc`.
DOC_MAX_CHARS = 200

_NAME = re.compile(r"[a-z0-9][a-z0-9_-]*/[A-Za-z0-9][A-Za-z0-9._-]*")
_TARGET = re.compile(r"[A-Za-z_][\w.]*:[A-Za-z_][\w.]*")
_TRAILER_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*")
_REMOTE = re.compile(r"[^\s]+")

#: The clock; tests replace it.
_now = time.time
#: The reparse tag of a Windows junction (`stat.IO_REPARSE_TAG_MOUNT_POINT` there).
_MOUNT_POINT = 0xA0000003
#: How the committer reads a folder's own entry, never through a link; tests replace it.
_lstat = os.lstat
#: Numbers this process's own index files.
_own_count = itertools.count(1)


# -- the spec -----------------------------------------------------------------------------

@dataclass(frozen=True)
class Spec:
    """What one committer pass commits, and how.

    `name` is `<module>/<name>`. `paths` are relative to `root`, the work tree's top, and
    read literally: `"."` is the whole tree, a directory takes what is under it; at most
    64 paths and 8 KiB in all. `author` (name, email) is set as author and committer.
    `min_interval_s` is the seconds since this author's last commit before another commit.
    `message` is the summary line, or fn(changes) -> str; None gives `<name>: N paths`.
    `trailers` is fn(changes, since) -> [(key, value)]. `prepare` is fn(PrepareContext) ->
    Prepared. Either callable may be given as a `"pkg.mod:fn"` string. `push` names the
    remote to push to (None: no push); `push_backoff_s` is the seconds after a failed push
    before the next attempt; `max_bytes` caps each file's size (None: no cap).

    Two fields say what runs it, for a reader such as repo's page, and change nothing in a
    pass: `doc` is one line saying what the spec does for its user (`commits and pushes
    your notes on its own`), and `timer` the `<module>/<name>` of the timer that runs it
    (its row id on the Services page). Each is None when its module says nothing.
    """

    name: str
    root: Path
    paths: tuple[str, ...]
    author: tuple[str, str]
    min_interval_s: float = 0
    message: str | Callable | None = None
    trailers: Callable | str | None = None
    prepare: Callable | str | None = None
    push: str | None = None
    push_backoff_s: float = 300
    max_bytes: int | None = 10 * 1024 * 1024
    doc: str | None = None
    timer: str | None = None


@dataclass(frozen=True)
class Prepared:
    """What a prepare step returns: paths to drop, each with its reason, or a refusal."""

    drop: tuple[tuple[str, str], ...] = ()
    refuse: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "drop", tuple((str(p), str(r)) for p, r in self.drop))


@dataclass(frozen=True)
class PrepareContext:
    """What a prepare step judges: the work tree's top, and our staged changes, each with
    its staged blob id (`Change.blob`). `index` is the pass's own index file, which holds
    the base commit's tree and our staging and nothing anyone else staged. `git(*args)`
    runs git there with a clean environment and that index (`own_index_env`); a path a
    prepare step passes it is its own to write literally."""

    root: Path
    changes: tuple[Change, ...]
    spec: str
    index: Path | None = None

    def git(self, *args: str, stdin_data: bytes | str | None = None,
            timeout_s: float = DEFAULT_TIMEOUT, binary: bool = False):
        extra = None if self.index is None else own_index_env(self.index)
        return git(self.root, *args, stdin_data=stdin_data, timeout_s=timeout_s, binary=binary,
                   extra_env=extra)


@dataclass(frozen=True)
class CommitResult:
    """One pass's outcome. `status` is the commit part's (one of `STATUSES`); `left` holds
    each path left out, with why, and each path a landed commit removed because its folder
    is now a link; `unjudged` each committed path prepare didn't judge;
    `pushed` the branches pushed level with their remote; `push_error` what failed in the
    push part; `hook_lines` every line git and the git hooks printed; `pushed_part`, for
    each branch pushed a piece short of its tip, `(branch, sent, left)`: the commits the
    piece sent and those still to go, as `git rev-list --count` counts them."""

    status: str
    detail: str = ""
    sha: str | None = None
    files: tuple[str, ...] = ()
    left: tuple[tuple[str, str], ...] = ()
    unjudged: tuple[str, ...] = ()
    pushed: tuple[str, ...] = ()
    push_error: str | None = None
    hook_lines: tuple[str, ...] = ()
    spec: str = ""
    detached: bool = False
    pushed_part: tuple[tuple[str, int, int], ...] = ()

    def line(self) -> str:
        """The one line a person or an agent who asked for the commit sees."""
        n = len(self.files)
        head = {
            "committed": f"committed {(self.sha or '')[:7]} ({n} path{'s' if n != 1 else ''})",
            "clean": "nothing to commit",
        }.get(self.status, self.status)
        text = f"repo: {self.spec} {head}"
        if self.detail:
            text += f": {self.detail}"
        if self.left:
            text += f"; left out {len(self.left)}: " + _named(
                f"{p} ({why})" for p, why in self.left)
        if self.unjudged:
            text += f"; committed unjudged {len(self.unjudged)}: " + _named(self.unjudged)
        if self.pushed:
            text += "; pushed " + ", ".join(self.pushed)
        for branch, sent, left in self.pushed_part:
            text += f"; pushed {sent} of {sent + left} commits of {branch} ({left} left)"
        if self.push_error:
            text += f"; push failed: {self.push_error}"
        if self.detached:
            text += "; HEAD is detached"
        return text

    @property
    def exit_code(self) -> int:
        """0 for a pass that did what it could; 3 refused; 1 an error or a failed push."""
        if self.status == "error" or self.push_error:
            return 1
        if self.status == "refused":
            return 3
        return 0

    def as_dict(self) -> dict:
        out = asdict(self)
        out["left"] = [list(x) for x in self.left]
        out["pushed_part"] = [list(x) for x in self.pushed_part]
        for name in ("files", "unjudged", "pushed", "hook_lines"):
            out[name] = list(out[name])
        out["line"] = self.line()
        return out


def _named(items) -> str:
    items = list(items)
    shown = ", ".join(items[:NAMED])
    return shown + (f" and {len(items) - NAMED} more" if len(items) > NAMED else "")


class SpecError(ValueError):
    """A spec the committer can't run or save; the message says what is wrong."""


def spec_problem(spec: Spec) -> str | None:
    """What is wrong with a spec, or None."""
    if not isinstance(spec, Spec):
        return f"a spec is a moxi_repo.Spec, not {type(spec).__name__}"
    if not isinstance(spec.name, str) or not _NAME.fullmatch(spec.name):
        return (f"spec name {spec.name!r}: it is <module>/<name>, lowercase letters, digits, "
                "'-' and '_' before the slash")
    if isinstance(spec.paths, str) or not isinstance(spec.paths, (tuple, list)):
        return "paths is a tuple of paths relative to root"
    if not spec.paths:
        return "paths is empty; name at least one path ('.' is the whole tree)"
    for p in spec.paths:
        if not isinstance(p, str) or not p or "\0" in p or os.path.isabs(p):
            return f"path {p!r}: each path is relative to root, not empty, with no NUL"
    problem = paths_problem(spec.paths)
    if problem:
        return f"paths: {problem}"
    if (not isinstance(spec.author, (tuple, list)) or len(spec.author) != 2
            or not all(isinstance(x, str) and x.strip() for x in spec.author)
            or any(c in "".join(spec.author) for c in "<>\n\0")):
        return "author is (name, email), each non-empty, with no '<', '>' or newline"
    for label, value in (("min_interval_s", spec.min_interval_s),
                         ("push_backoff_s", spec.push_backoff_s)):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            return f"{label} is a number of seconds, 0 or more"
    if spec.max_bytes is not None and (isinstance(spec.max_bytes, bool)
                                       or not isinstance(spec.max_bytes, int)
                                       or spec.max_bytes <= 0):
        return "max_bytes is a positive number of bytes, or None for no cap"
    if spec.message is not None and not callable(spec.message) and (
            not isinstance(spec.message, str) or not spec.message.strip()):
        return "message is a summary line, a callable, or None"
    for label, value in (("trailers", spec.trailers), ("prepare", spec.prepare)):
        if value is not None and not callable(value) and not (
                isinstance(value, str) and _TARGET.fullmatch(value)):
            return f"{label} is a callable, a 'pkg.mod:fn' string, or None"
    if spec.push is not None and (not isinstance(spec.push, str)
                                  or not _REMOTE.fullmatch(spec.push)):
        return "push names a remote, or is None"
    if spec.doc is not None and (not isinstance(spec.doc, str) or not spec.doc.strip()
                                 or "\n" in spec.doc or "\0" in spec.doc
                                 or len(spec.doc) > DOC_MAX_CHARS):
        return f"doc is one line of at most {DOC_MAX_CHARS} characters, or None"
    if spec.timer is not None and (not isinstance(spec.timer, str)
                                   or not _NAME.fullmatch(spec.timer)):
        return "timer is the <module>/<name> of a timer, or None"
    return None


def _load(target, label: str) -> Callable:
    if callable(target):
        return target
    from importlib import import_module

    module, _, attr = target.partition(":")
    try:
        obj = import_module(module)
        for part in attr.split("."):
            obj = getattr(obj, part)
    except Exception as exc:  # noqa: BLE001 - any failure to load is the spec's error
        raise SpecError(f"{label} {target} can't be loaded: {_describe(exc)}") from None
    if not callable(obj):
        raise SpecError(f"{label} {target} is not callable")
    return obj


def _describe(exc: BaseException) -> str:
    text = str(exc).strip().splitlines()
    return type(exc).__name__ + (f": {text[0]}" if text else "")


# -- where, and the lock ------------------------------------------------------------------

class _Where:
    __slots__ = ("top", "cgd", "git_dir")

    def __init__(self, top: Path, cgd: Path, git_dir: Path):
        self.top, self.cgd, self.git_dir = top, cgd, git_dir

    @property
    def own(self) -> Path:
        return self.cgd / OWN_DIR


def _where(root, *, exact: bool = True) -> _Where:
    """The work tree's top, its common git dir and its git dir; raises SpecError. With
    `exact` (a spec's root), `root` must be the work tree's top; without it, any path
    inside the work tree will do."""
    root = Path(root)
    if not root.is_dir():
        raise SpecError(f"{root} is not a directory")
    done = git(root, "rev-parse", "--path-format=absolute", "--git-common-dir",
               "--show-toplevel", "--git-dir")
    lines = done.stdout.splitlines()
    if done.returncode != 0 or len(lines) != 3:
        raise SpecError(f"{root} is not in a git work tree")
    cgd, found, git_dir = (Path(x) for x in lines)
    if exact and os.path.realpath(found) != os.path.realpath(root):
        raise SpecError(f"root {root} is not the top of its work tree ({found})")
    return _Where(found, cgd, git_dir)


# This thread's passes: the common git dirs whose committer lock it holds.
_held = threading.local()


def _held_here() -> set[str]:
    if not hasattr(_held, "dirs"):
        _held.dirs = set()
    return _held.dirs


# One gate per lock file, so this process's threads queue for the committer's lock (the
# lock file itself refuses a second thread of the same process at once).
_gates: dict[str, threading.Lock] = {}
_gates_guard = threading.Lock()


@contextlib.contextmanager
def _take(where: _Where, wait: float | None):
    """Hold the committer's lock for the block, waiting up to `wait` seconds (None: as
    long as it takes; 0: try once) behind other processes and this process's other
    threads alike. Raises `moxi.files.LockTimeout` when the wait runs out, and
    `RuntimeError` when this thread already holds it."""
    from moxi import files

    path = where.own / LOCK
    key = _records.key_of(where.cgd)
    if key in _held_here():
        raise RuntimeError(f"{path} is already held by this thread")
    with _gates_guard:
        gate = _gates.setdefault(os.path.abspath(path), threading.Lock())
    deadline = None if wait is None else time.monotonic() + wait
    if wait is None:
        got = gate.acquire()
    elif wait > 0:
        # a timed acquire can return a little before its timeout on Windows
        while not gate.acquire(timeout=max(0.0, deadline - time.monotonic())):
            if time.monotonic() >= deadline:
                raise files.LockTimeout(path, os.getpid())
        got = True
    else:
        got = gate.acquire(blocking=False)
    if not got:
        raise files.LockTimeout(path, os.getpid())
    try:
        left = None if deadline is None else max(0.0, deadline - time.monotonic())
        with files.lock(path, timeout_s=left):
            _held_here().add(key)
            try:
                yield
            finally:
                _held_here().discard(key)
    finally:
        gate.release()


@contextlib.contextmanager
def _locked(where: _Where, wait: float | None):
    """Hold the committer's lock for the block; yields False, holding nothing, when another
    pass holds it past `wait`."""
    from moxi import files

    with contextlib.ExitStack() as stack:
        try:
            stack.enter_context(_take(where, wait))
        except (files.LockTimeout, RuntimeError):
            yield False
            return
        yield True


# -- the state file -----------------------------------------------------------------------

def _state_path(cgd) -> Path:
    return Path(cgd) / OWN_DIR / STATE


def read_state(cgd) -> dict:
    """The repo's state file: {"specs": {name: entry}}, and while a pass's commit is owed
    to the work tree's index, its debt under `OWED`."""
    try:
        data = json.loads(_state_path(cgd).read_bytes())
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict) or not isinstance(data.get("specs"), dict):
        data = {"specs": {}}
    return data


def _change_data(cgd, fn: Callable[[dict], None]) -> None:
    """Edit the whole state file under its lock."""
    from moxi import files

    def edit(old: bytes | None) -> bytes:
        try:
            data = json.loads(old) if old else {}
        except ValueError:
            data = {}
        if not isinstance(data, dict) or not isinstance(data.get("specs"), dict):
            data = {"specs": {}}
        fn(data)
        return (json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False)
                + "\n").encode("utf-8", "surrogateescape")

    files.update(_state_path(cgd), edit)


def _change_state(cgd, fn: Callable[[dict], None]) -> None:
    _change_data(cgd, lambda data: fn(data["specs"]))


def _debt(data: dict) -> dict | None:
    """The state file's debt, when it is whole."""
    debt = data.get(OWED)
    if not isinstance(debt, dict):
        return None
    if not all(isinstance(debt.get(k), str) and debt.get(k)
               for k in ("commit", "ref", "top", "git_dir", "tree")):
        return None
    if not (debt.get("parent") is None or isinstance(debt.get("parent"), str)):
        return None
    return debt


def _clear_debt(cgd, commit: str | None) -> None:
    """Drop the debt naming `commit` (None: whatever the state file holds)."""
    def edit(data: dict) -> None:
        debt = data.get(OWED)
        if commit is None or (isinstance(debt, dict) and debt.get("commit") == commit):
            data.pop(OWED, None)

    _change_data(cgd, edit)


# -- saved specs --------------------------------------------------------------------------

def _config_specs(cgd) -> dict[str, dict[str, list[str]]]:
    """Every saved spec in the repo's git config: name -> {variable: [values]}."""
    done = git(cgd, f"--git-dir={cgd}", "config", "--local", "-z", "--get-regexp",
               r"^moxi-repo\.spec\.", binary=True)
    out: dict[str, dict[str, list[str]]] = {}
    if done.returncode != 0:
        return out
    for item in done.stdout.split(b"\0"):
        if not item:
            continue
        key, _, value = item.partition(b"\n")
        key_text = os.fsdecode(key)
        if not key_text.startswith(SPEC_PREFIX):
            continue
        name, _, var = key_text[len(SPEC_PREFIX):].rpartition(".")
        out.setdefault(name, {}).setdefault(var, []).append(os.fsdecode(value))
    return out


def _one(section: dict[str, list[str]], var: str) -> str | None:
    values = section.get(var)
    return values[-1] if values else None


def _number(section, var: str, default, kind=float):
    value = _one(section, var)
    if value is None:
        return default
    if kind is int and value == "none":
        return None
    try:
        return kind(value)
    except ValueError:
        raise SpecError(f"saved {var} = {value!r} is not a number") from None


#: Spec keys an earlier repo saved, by the key that replaced each. A saved spec that still
#: has one is refused, naming the new key: `save_spec` writes the new keys.
RENAMED_SPEC_KEYS = {"min-interval": "min-interval-s", "push-backoff": "push-backoff-s"}


def _from_section(top: Path, name: str, section: dict[str, list[str]]) -> Spec:
    for old, new in RENAMED_SPEC_KEYS.items():
        if old in section:
            raise SpecError(f"saved {old} is renamed: set {new} instead (save the spec "
                            "again)")
    author = _one(section, "author") or ""
    found = re.fullmatch(r"(.+?) <([^<>]+)>", author)
    if not found:
        raise SpecError(f"saved author = {author!r} is not 'name <email>'")
    spec = Spec(name=name, root=top, paths=tuple(section.get("paths", ())),
                author=(found.group(1), found.group(2)),
                min_interval_s=_number(section, "min-interval-s", 0),
                message=_one(section, "message"), trailers=_one(section, "trailers"),
                prepare=_one(section, "prepare"), push=_one(section, "push") or None,
                push_backoff_s=_number(section, "push-backoff-s", 300),
                max_bytes=_number(section, "max-bytes", 10 * 1024 * 1024, int),
                doc=_one(section, "doc"), timer=_one(section, "timer"))
    problem = spec_problem(spec)
    if problem:
        raise SpecError(f"the saved spec: {problem}")
    return spec


def saved_spec(root, name: str) -> Spec | None:
    """The spec saved as `name` in the repo at `root`, or None when there is none; raises
    SpecError when its section can't be read as a spec."""
    where = _where(root)
    section = _config_specs(where.cgd).get(name)
    return None if section is None else _from_section(where.top, name, section)


def saved_names(cgd) -> list[str]:
    return sorted(_config_specs(cgd))


def _plain(x: float) -> str:
    return str(int(x)) if float(x) == int(x) else repr(float(x))


def _fields(spec: Spec) -> list[tuple[str, str]]:
    out = [("paths", p) for p in spec.paths]
    out.append(("author", f"{spec.author[0]} <{spec.author[1]}>"))
    out.append(("min-interval-s", _plain(spec.min_interval_s)))
    for var, value in (("message", spec.message), ("trailers", spec.trailers),
                       ("prepare", spec.prepare), ("push", spec.push), ("doc", spec.doc),
                       ("timer", spec.timer)):
        if value is not None:
            out.append((var, value))
    out.append(("push-backoff-s", _plain(spec.push_backoff_s)))
    out.append(("max-bytes", "none" if spec.max_bytes is None else str(spec.max_bytes)))
    return out


def save_spec(spec: Spec, *, wait_s: float = 30) -> None:
    """Write `spec` into its repo's git config as `[moxi-repo "spec.<name>"]`, replacing
    what was saved under that name, so `commit_saved` and `moxi repo commit` run it.

    Its callables must be `"pkg.mod:fn"` strings; a `message` is saved as the summary line
    it is. Raises SpecError for a spec that can't be saved, and `moxi.files.LockTimeout`
    when a pass holds the committer's lock past `wait_s` seconds.
    """
    problem = spec_problem(spec)
    if problem:
        raise SpecError(problem)
    for label, value in (("message", spec.message), ("trailers", spec.trailers),
                         ("prepare", spec.prepare)):
        if callable(value):
            raise SpecError(f"{label} is a callable; a saved spec takes a 'pkg.mod:fn' "
                            "string" + (" (or a summary line)" if label == "message" else ""))
    where = _where(spec.root)
    with _take(where, wait_s):
        section = f"{SPEC_PREFIX}{spec.name}"
        if spec.name in _config_specs(where.cgd):
            done = _config_write(where.top, "--remove-section", section)
            if done.returncode != 0:
                raise SpecError(f"git config could not replace the saved spec: "
                                f"{done.stderr.strip()}")
        for var, value in _fields(spec):
            done = _config_write(where.top, "--add", f"{section}.{var}", value)
            if done.returncode != 0:
                raise SpecError(f"git config could not save {var}: {done.stderr.strip()}")
    _index(where)


def _config_write(top: Path, *args: str):
    """One `git config --local` write; while another git holds the config lock, it is
    tried twice more, 20 ms and 50 ms later."""
    for delay in (0, 0.02, 0.05):
        if delay:
            time.sleep(delay)
        done = git(top, "config", "--local", *args)
        if done.returncode == 0:
            break
    return done


def remove_spec(root, name: str, *, wait_s: float = 30) -> list[str]:
    """Forget a spec, saved or not: its saved section, its state-file entry and its doctor
    records. Returns a line for each thing removed (none when there was nothing)."""
    where = _where(root)
    lines: list[str] = []
    with _take(where, wait_s):
        if name in _config_specs(where.cgd):
            done = _config_write(where.top, "--remove-section", f"{SPEC_PREFIX}{name}")
            if done.returncode != 0:
                raise SpecError(f"git config could not remove the saved spec {name}: "
                                f"{done.stderr.strip()}")
            lines.append(f"removed the saved spec {name} from {where.top}")
        if name in read_state(where.cgd)["specs"]:
            _change_state(where.cgd, lambda specs: specs.pop(name, None))
            lines.append(f"removed {name}'s state from {where.top}")
        for key in _spec_keys(where.cgd, name):
            _records.close_record(key)
            lines.append(f"cleared the doctor record {key}")
    return lines


def _spec_keys(cgd, name: str) -> list[str]:
    want = _records.key_of(cgd)
    return sorted(k for k, v in _records.ledger().items()
                  if v.get("cgd") == want and v.get("kind") in ("commit", "push")
                  and (v.get("subject") or {}).get("spec") == name)


# -- one pass -----------------------------------------------------------------------------

class _Pass:
    """What one pass found and did, gathered as it goes."""

    def __init__(self, name: str, where: _Where | None):
        self.name, self.where = name, where
        self.status: str | None = None
        self.detail = ""
        self.sha: str | None = None
        self.files: list[str] = []
        self.left: list[tuple[str, str]] = []
        #: path -> the folder above it that is now a link, for each path taken out
        self.behind: dict[str, str] = {}
        #: how many paths wait for the next pass
        self.waiting = 0
        self.dropped = False
        self.unjudged: list[str] = []
        self.pushed: list[str] = []
        self.push_errors: list[str] = []
        self.hook_lines: list[str] = []
        self.detached = False
        #: branch -> (text, fix) to write, or None to clear
        self.push_records: dict[str, tuple[str, str] | None] = {}
        #: branch -> its state entry, or None to drop it
        self.push_state: dict[str, dict | None] = {}
        #: the pass's own index files, removed when it ends
        self.own_files: list[Path] = []
        #: True when the pass ended `index-busy` because git's index lock was held
        self.lock_busy = False
        #: the work tree whose index lock held the pass, when not its own
        self.lock_at: _Where | None = None
        #: the lines of the push part's successful pushes (also in `hook_lines`)
        self.push_lines: list[str] = []
        #: branch -> the sha a push of it sent, or None to forget it
        self.pushed_sha: dict[str, str | None] = {}
        #: branch -> when a push of it went out
        self.pushed_at: dict[str, float] = {}
        #: branch -> its piece size entry (`{"step": n, "slow": k}`), or None to drop it
        self.push_step: dict[str, dict | None] = {}
        #: (branch, sent, left) of each piece short of its branch's tip that went up
        self.pushed_part: list[tuple[str, int, int]] = []
        #: True once the pass's commit has landed
        self.landed = False
        #: why the pass's landed commit is still owed to the work tree's index
        self.owed: str | None = None
        #: the spec whose debt the pass paid
        self.paid_spec: str | None = None
        #: True once the pass released the old stranded records
        self.released = False

    def end(self, status: str, detail: str = "") -> None:
        self.status, self.detail = status, detail

    def _behind_left(self) -> tuple[tuple[str, str], ...]:
        if not self.landed:
            return ()
        return tuple((path, _behind_reason(link_dir))
                     for path, link_dir in self.behind.items())

    def result(self) -> CommitResult:
        return CommitResult(
            status=self.status or "error", detail=self.detail, sha=self.sha,
            files=tuple(self.files), left=tuple(self.left) + self._behind_left(),
            unjudged=tuple(self.unjudged),
            pushed=tuple(self.pushed),
            push_error="; ".join(self.push_errors) or None,
            hook_lines=tuple(self.hook_lines), spec=self.name, detached=self.detached,
            pushed_part=tuple(self.pushed_part))


def commit(spec: Spec, *, wait_s: float = 0) -> CommitResult:
    """Run one pass of `spec`. Never raises.

    `wait_s` is how long to wait for another pass's lock (0: try once, and a held lock
    returns `busy` at once)."""
    name = getattr(spec, "name", "")
    try:
        if not isinstance(spec, Spec):
            return CommitResult("error", spec_problem(spec) or "not a spec", spec=str(name))
        if not isinstance(name, str) or not _NAME.fullmatch(name):
            return CommitResult("error", spec_problem(spec) or "bad name", spec=str(name))
        try:
            where = _where(spec.root)
        except SpecError as exc:
            return CommitResult("error", str(exc), spec=name)
        return _run(name, where, wait_s, lambda: spec)
    except Exception as exc:  # noqa: BLE001 - a pass never raises at its caller
        return CommitResult("error", f"the pass failed: {_describe(exc)}", spec=str(name))


def commit_saved(root, name: str, *, wait_s: float = 0) -> CommitResult:
    """Run one pass of the spec saved as `name` in the repo at `root`. Never raises."""
    try:
        try:
            where = _where(root)
        except SpecError as exc:
            return CommitResult("error", str(exc), spec=name)

        def load() -> Spec | None:
            section = _config_specs(where.cgd).get(name)
            if section is None:
                return None
            return _from_section(where.top, name, section)

        return _run(name, where, wait_s, load)
    except Exception as exc:  # noqa: BLE001
        return CommitResult("error", f"the pass failed: {_describe(exc)}", spec=name)


def _run(name: str, where: _Where, wait: float, load: Callable[[], Spec | None]
         ) -> CommitResult:
    p = _Pass(name, where)
    with _locked(where, wait) as held:
        if not held:
            p.end("busy", "another pass holds the committer's lock"
                  + (f" (waited {_plain(wait)} s)" if wait else ""))
            return p.result()
        try:
            _held_pass(p, where, load)
        finally:
            _remove_own_files(where, p.own_files)
    return p.result()


def _held_pass(p: _Pass, where: _Where, load: Callable[[], Spec | None]) -> None:
    """The three parts of a pass, under the committer's lock."""
    name = p.name
    state = read_state(where.cgd)["specs"].get(name) or {}
    try:
        spec = load()
    except SpecError as exc:
        p.end("error", str(exc))
        _record_part(p, None, state)
        return
    if spec is None:
        p.end("error", f"no spec named {name} is saved in {where.top}")
        return
    problem = spec_problem(spec)
    if problem:
        p.end("error", problem)
    else:
        try:
            _commit_part(spec, p, state)
        except Exception as exc:  # noqa: BLE001 - the push and record parts still run
            what = str(exc) if isinstance(exc, SpecError) else _describe(exc)
            if p.landed:
                p.end("committed", f"after the commit landed: {what}")
            else:
                p.end("error", what)
    if _pushable(spec):
        try:
            _push_part(spec, p, state)
        except Exception as exc:  # noqa: BLE001 - the record part still runs
            p.push_errors.append(f"the push part failed: {_describe(exc)}")
    _record_part(p, spec, state)


# -- the commit part ----------------------------------------------------------------------

def _g(p: _Pass, *args: str, **kw):
    return git(p.where.top, *args, **kw)


def _stdin(paths) -> bytes:
    return b"".join(os.fsencode(literal_pathspec(x)) + b"\0" for x in paths)


def _bre(text: str) -> str:
    return re.sub(r"([\\.\[\]*^$])", r"\\\1", text)


def _last_commit(p: _Pass, author: tuple[str, str]) -> float | None:
    return last_commit_time(p.where.top, author)


def last_commit_time(top, author: tuple[str, str]) -> float | None:
    """The commit time of `author`'s newest commit on any ref of the repo at `top`, or
    None when there is none."""
    found = last_commit(top, author)
    return None if found is None else found[1]


def last_commit(top, author: tuple[str, str]) -> tuple[str, float] | None:
    """The hash and commit time of `author`'s newest commit on any ref of the repo at
    `top`, or None when there is none."""
    who = f"^{_bre(author[0])} <{_bre(author[1])}>$"
    done = git(top, "log", "--all", "-1", "--basic-regexp", f"--author={who}",
               "--format=%H %ct")
    sha, _, when = done.stdout.strip().partition(" ")
    try:
        return (sha, float(when)) if done.returncode == 0 and sha else None
    except ValueError:
        return None


def _dirty(p: _Pass, paths) -> list[tuple[str, str]]:
    done = _g(p, "status", "--porcelain", "-z", "--untracked-files=all", "--no-renames",
              "--", *(literal_pathspec(x) for x in paths), binary=True)
    if done.returncode != 0:
        raise GitFailed(("status",), done.returncode, done.stderr)
    out = []
    for item in done.stdout.split(b"\0"):
        if len(item) > 3:
            out.append((item[:2].decode("ascii", "replace"), os.fsdecode(item[3:])))
    return out


def _staged(p: _Pass, paths, *, renames: bool, base: str,
            index: Path | None = None) -> list[Change]:
    """What is staged against `base` under `paths`, in the shared index or `index`."""
    return changes(p.where.top, staged=True, paths=paths, renames=renames, base=base,
                   index=index)


def _blobs(entries: list[Change]) -> dict[str, str | None]:
    """Path -> staged blob (None for a deletion), with a rename as its two sides."""
    out: dict[str, str | None] = {}
    for c in entries:
        if c.old_path is not None:
            out[c.old_path] = None
        out[c.path] = c.blob
    return out


def _sides(ours: list[Change]) -> list[str]:
    return [x for c in ours for x in ((c.path, c.old_path) if c.old_path else (c.path,))]


def _head_ref(p: _Pass) -> str:
    """The ref a commit on HEAD moves: the branch HEAD names, or `HEAD` when detached."""
    done = _g(p, "symbolic-ref", "-q", "HEAD")
    ref = done.stdout.strip()
    return ref if done.returncode == 0 and ref else "HEAD"


def _owed_words(p: _Pass, debt: dict) -> str:
    """"the index of N paths commit <sha> changed is owed"."""
    try:
        n = len(catchup.changed_paths(p.where.top, debt.get("parent"), debt["commit"]))
        what = f"{n} path{'s' if n != 1 else ''}"
    except (GitFailed, OSError, subprocess.SubprocessError):
        what = "the paths"
    return f"the index of {what} commit {debt['commit'][:7]} changed is owed"


def _tree_name(where: _Where) -> str:
    """The work tree's name in its repo: its git dir relative to the common git dir, `.`
    for the main work tree and `worktrees/<id>` for a linked one."""
    try:
        rel = os.path.relpath(os.path.realpath(where.git_dir), os.path.realpath(where.cgd))
    except ValueError:  # on another drive: no name in the repo
        return ".."
    return Path(rel).as_posix()


def _named_git_dir(cgd: Path, tree: str) -> Path | None:
    """The git dir of the work tree named `tree` in the repo whose common git dir is
    `cgd`; None for a name no work tree can have."""
    if tree == ".":
        return cgd
    parts = tree.split("/")
    if len(parts) == 2 and parts[0] == "worktrees" and parts[1] not in ("", ".", ".."):
        return cgd / "worktrees" / parts[1]
    return None


def _tops_of(cgd: Path, git_dir: Path, tree: str) -> list[Path]:
    """Where the work tree of `git_dir` stands now, as git keeps it: for a linked work
    tree the `gitdir` file `git worktree move` rewrites (the path of its `.git` file);
    for the main one the folder that holds the common git dir."""
    if tree == ".":
        return [cgd.parent]
    try:
        text = (git_dir / "gitdir").read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return []
    return [(git_dir / text).parent] if text else []


def _owed_to(where: _Where, debt: dict) -> _Where | None:
    """The work tree whose index `debt` is owed to: the one its landing ran in, which may
    be another linked work tree of the repo, found again where it stands after a move;
    None once its git dir is gone from the repo or no work tree answers for it."""
    git_dir = _named_git_dir(where.cgd, debt["tree"])
    if git_dir is None or not git_dir.is_dir():
        return None
    if os.path.realpath(git_dir) == os.path.realpath(where.git_dir):
        return where
    for top in (Path(debt["top"]), *_tops_of(where.cgd, git_dir, debt["tree"])):
        try:
            found = _where(top)
        except SpecError:
            continue
        if os.path.realpath(found.git_dir) == os.path.realpath(git_dir):
            return found
    return None


def _same_tree(a: _Where, b: _Where) -> bool:
    return os.path.realpath(a.git_dir) == os.path.realpath(b.git_dir)


def _settle(p: _Pass) -> bool:
    """Pay the repo's debt to the index it is owed to, if it owes one, and release any old
    stranded record in the pass's own work tree, before anything else the commit part
    does; False when the pass ended `index-busy` because it couldn't."""
    where = p.where
    data = read_state(where.cgd)
    debt = _debt(data)
    if debt is None and OWED in data:
        _clear_debt(where.cgd, None)
    # The stranded records passes kept before they staged in an index of their own:
    # path -> the blob left staged (None: a deletion). Released once, never written again.
    entries = [e for e in data["specs"].values() if isinstance(e, dict)]
    legacy = any("stranded" in e for e in entries)
    stranded: dict[str, str | None] = {}
    for entry in entries:
        record = entry.get("stranded")
        if isinstance(record, dict):
            stranded.update({k: v for k, v in record.items()
                             if k and (v is None or isinstance(v, str))})
    if debt is None and not legacy:
        return True
    # (work tree, debt or None, stranded): one catch-up per work tree whose index is owed.
    pays: list[tuple[_Where, dict | None, dict[str, str | None]]] = []
    with_debt = False
    if debt is not None:
        at = _owed_to(where, debt)
        # A HEAD debt is read in its own work tree, whose HEAD its landing moved.
        found = "gone" if at is None else catchup.settle(at.top, debt["ref"], debt["commit"])
        if found is None:
            p.end("index-busy", f"the lock of {debt['ref']} was held through "
                                f"{catchup.SETTLE_TRIES} tries; " + _owed_words(p, debt))
            return False
        if found != "due":
            # Never landed, or owed to a work tree that is gone with its index.
            _clear_debt(where.cgd, debt["commit"])
        elif at is not None and _same_tree(at, where):
            pays.append((where, debt, stranded))
            with_debt = True
        elif at is not None:
            pays.append((at, debt, {}))
    if legacy and not with_debt:
        pays.append((where, None, stranded))
    for at, owed, release in pays:
        pair = None if owed is None else (owed.get("parent"), owed["commit"])
        if not catchup.catch_up(at.top, at.git_dir, at.own, owed=pair, stranded=release):
            p.lock_busy = True
            mine = _same_tree(at, where)
            p.lock_at = None if mine else at
            why = (_owed_words(p, owed) if owed is not None else
                   f"{len(release)} path{'s' if len(release) != 1 else ''} of an old "
                   "stranded record are still staged")
            whose = "git's index lock" if mine else f"git's index lock of {at.top}"
            p.end("index-busy", f"{whose} is held; " + why)
            return False
        if owed is not None:
            _clear_debt(where.cgd, owed["commit"])
            p.paid_spec = owed.get("spec") if isinstance(owed.get("spec"), str) else None
    if legacy:
        def drop(specs: dict) -> None:
            for entry in specs.values():
                if isinstance(entry, dict):
                    entry.pop("stranded", None)

        _change_state(where.cgd, drop)
        p.released = True
    return True


def _owe(p: _Pass, spec: Spec, base: _Base, new: str) -> None:
    """Write the debt of a landing: `new`, its parent and the ref it moves."""
    debt = {"commit": new, "parent": base.commit, "ref": base.ref, "spec": spec.name,
            "at": _now(), "top": os.fspath(p.where.top),
            "git_dir": os.fspath(p.where.git_dir), "tree": _tree_name(p.where)}
    _change_data(p.where.cgd, lambda data: data.__setitem__(OWED, debt))


class _Again(Exception):
    """The branch moved, or HEAD now names another ref: the pass starts again."""


class _Base:
    """The commit a pass works from (None on an unborn branch), the tree to compare
    against, and the ref its commit moves."""

    __slots__ = ("commit", "tree", "ref")

    def __init__(self, commit: str | None, tree: str, ref: str):
        self.commit, self.tree, self.ref = commit, tree, ref


def _commit_part(spec: Spec, p: _Pass, state: dict) -> None:
    if not _settle(p):
        return
    now = _now()
    since = _last_commit(p, spec.author)
    if spec.min_interval_s and since is not None and now - since < spec.min_interval_s:
        p.end("throttled", f"the last commit by {spec.author[0]} was {int(now - since)} s "
                           f"ago; the interval is {_plain(spec.min_interval_s)} s")
        return
    for _ in (1, 2):
        try:
            _attempt(spec, p, since)
            return
        except _Again:
            continue
    p.end("index-busy", "another git committed during the pass")


def _attempt(spec: Spec, p: _Pass, since: float | None) -> None:
    """One try at a commit from one base; raises `_Again` when the branch moved."""
    p.left, p.dropped, p.unjudged, p.hook_lines = [], False, [], []
    p.behind, p.waiting = {}, 0
    commit_id = head_commit(p.where.top)
    base = _Base(commit_id, commit_id or empty_tree(p.where.top), _head_ref(p))
    deadline = time.monotonic() + ADD_PASS_S
    index: Path | None = None
    # The second try's paths: those of the batches git refused on the first.
    retry: set[str] | None = None
    staged, failed = 0, ""
    for attempt in (1, 2):
        candidates = _dirty(p, spec.paths)
        if retry is not None:
            candidates = [c for c in candidates if c[1] in retry]
        if not candidates:
            break
        before = _blobs(_staged(p, spec.paths, renames=False, base=base.tree))
        stage = []
        behind: list[str] = []
        seen_dirs: dict[str, str | None] = {}
        for _, path in candidates:
            if path in before:
                p.left.append((path, "staged by someone else"))
            elif path.endswith("/"):
                p.left.append((path, "a nested repository"))
            elif (link := _link_above(p.where.top, path, seen_dirs)) is not None:
                p.behind[path] = link
                behind.append(path)
            elif spec.max_bytes is not None and _size(p.where.top / path) > spec.max_bytes:
                p.left.append((path, f"over {spec.max_bytes} bytes"))
            else:
                stage.append(path)
        if not stage and not behind:
            break
        if index is None:
            index = _own_index(p, base)
        if behind:
            _force_remove(p, index, behind)
        if len(stage) > ADD_PASS_PATHS:
            p.waiting += len(stage) - ADD_PASS_PATHS
            stage = stage[:ADD_PASS_PATHS]
        added = _add_batches(p, index, stage, deadline, split=attempt == 2)
        staged += added.staged
        failed = added.failed or failed
        if not added.refused:
            break
        retry = set(added.refused)
    if failed and not staged:
        p.end("error", "git add failed for every batch: " + failed)
        return
    if index is None or (not staged and not p.behind):
        p.end("clean")
        return
    ours = _staged(p, spec.paths, renames=True, base=base.tree, index=index)
    if not ours:
        p.end("clean")
        return

    if spec.prepare is not None:
        try:
            fn = _load(spec.prepare, "prepare")
            got = fn(PrepareContext(root=p.where.top, changes=tuple(ours), spec=spec.name,
                                    index=index))
        except Exception as exc:  # noqa: BLE001 - a prepare step that raises is an error
            p.end("error", f"prepare raised {_describe(exc)}")
            return
        if not isinstance(got, Prepared):
            p.end("error", f"prepare returned {type(got).__name__}, not a Prepared")
            return
        if got.refuse is not None:
            p.end("refused", f"prepare refused: {got.refuse}")
            return
        ours = _drop(p, spec, ours, dict(got.drop), index, base)
        if ours is None:
            return
        if not ours:
            p.end("clean")
            return

    try:
        message = _message(spec, ours)
        trailers = _trailers(spec, ours, since)
    except SpecError as exc:
        p.end("error", str(exc))
        return
    _commit_and_land(spec, p, index, base, ours, message, trailers)


def _own_index(p: _Pass, base: _Base) -> Path:
    """A new index file of the pass's own: a copy of the work tree's index (its stat data
    kept) with `base`'s tree read into it."""
    index = p.where.own / f"{OWN_INDEX}.{os.getpid()}.{next(_own_count)}"
    p.own_files.append(index)
    shared = p.where.git_dir / "index"
    if shared.exists():
        shutil.copy2(shared, index)
    env = own_index_env(index)
    if base.commit is None:
        done = _g(p, "read-tree", "--empty", extra_env=env)
    else:
        done = _g(p, "read-tree", "-m", base.commit, extra_env=env)
        if done.returncode != 0:
            # An index git can't merge into (one in conflict): read the tree afresh.
            index.unlink(missing_ok=True)
            done = _g(p, "read-tree", base.commit, extra_env=env)
    if done.returncode != 0:
        raise GitFailed(("read-tree",), done.returncode, done.stderr)
    return index


def _behind_reason(link_dir: str) -> str:
    return f"removed from the index: its folder {link_dir} is now a link"


def _is_link(st) -> bool:
    """Whether an `lstat` result is a link, or on Windows a junction."""
    return stat.S_ISLNK(st.st_mode) or getattr(st, "st_reparse_tag", 0) == _MOUNT_POINT


def _link_above(top: Path, path: str, seen_dirs: dict[str, str | None]) -> str | None:
    """The folder above `path` (relative to `top`) that is now a link, the first from the
    top down, or None. Each folder's own entry is read with `_lstat`, never through a
    link; one missing, unreadable or no longer a folder ends the walk with None.
    `seen_dirs` keeps each folder's answer for the next path: `link`, `folder`, or
    None."""
    parts = path.split("/")[:-1]
    for n in range(1, len(parts) + 1):
        parent_dir = "/".join(parts[:n])
        if parent_dir not in seen_dirs:
            try:
                st = _lstat(top / parent_dir)
            except OSError:
                kind = None
            else:
                kind = ("link" if _is_link(st) else
                        "folder" if stat.S_ISDIR(st.st_mode) else None)
            seen_dirs[parent_dir] = kind
        kind = seen_dirs[parent_dir]
        if kind == "link":
            return parent_dir
        if kind is None:
            return None
    return None


def _still_a_link(top: Path, link_dir: str) -> bool:
    try:
        return _is_link(_lstat(top / link_dir))
    except OSError:
        return False


def _force_remove(p: _Pass, index: Path, paths: list[str]) -> None:
    """Take `paths` out of the own index, reading nothing in the work tree."""
    data = b"".join(os.fsencode(x) + b"\0" for x in paths)
    done = _g(p, "update-index", "--force-remove", "-z", "--stdin", stdin_data=data,
              extra_env=own_index_env(index))
    if done.returncode != 0:
        raise GitFailed(("update-index",), done.returncode, done.stderr)


class _Added:
    """What `_add_batches` did: how many paths it staged, the paths of the batches git
    refused that it left for a second try, and the words of the last failure it named
    ("" for none)."""

    __slots__ = ("staged", "refused", "failed", "splits")

    def __init__(self) -> None:
        self.staged, self.refused, self.failed, self.splits = 0, [], "", 0


def _batches(p: _Pass, paths: list[str]) -> list[list[str]]:
    """`paths` in order, cut into batches of at most `ADD_BATCH_PATHS` paths and
    `ADD_BATCH_BYTES` bytes."""
    out: list[list[str]] = []
    batch: list[str] = []
    size = 0
    for path in paths:
        n = _size(p.where.top / path)
        if batch and (len(batch) >= ADD_BATCH_PATHS or size + n > ADD_BATCH_BYTES):
            out.append(batch)
            batch, size = [], 0
        batch.append(path)
        size += n
    if batch:
        out.append(batch)
    return out


def _add(p: _Pass, index: Path, paths: list[str]) -> tuple[str, str] | None:
    """`git add` of `paths` on the own index, under `ADD_BATCH_TIMEOUT_S`: None when git
    took them, else ("time" or "refused", why)."""
    try:
        done = _g(p, "add", "--all", "--pathspec-from-file=-", "--pathspec-file-nul",
                  stdin_data=_stdin(paths), extra_env=own_index_env(index),
                  timeout_s=ADD_BATCH_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        # git writes the index to its lock and renames it, so a git stopped partway leaves
        # the index as the batches before it left it, and maybe the lock, the pass's own.
        index.with_name(index.name + ".lock").unlink(missing_ok=True)
        return "time", f"git add ran past {ADD_BATCH_TIMEOUT_S:g} s"
    if done.returncode == 0:
        return None
    return "refused", _last_line(done.stderr)


def _add_batches(p: _Pass, index: Path, paths: list[str], deadline: float, *,
                 split: bool) -> _Added:
    """Stage `paths` in the own index batch by batch, each batch's failure its own. A
    batch that runs out of time is left out, its paths named. One git refuses is kept for
    a second try, or with `split` halved until the paths git refuses are found, each named;
    past `ADD_SPLIT_CALLS` halving adds a piece is named whole. No batch starts after
    `deadline`: its paths wait for the next pass."""
    out = _Added()
    batches = _batches(p, paths)
    for number, batch in enumerate(batches):
        if time.monotonic() >= deadline:
            p.waiting += sum(len(x) for x in batches[number:])
            break
        pieces = [batch]
        while pieces:
            piece = pieces.pop()
            failed = _add(p, index, piece)
            if failed is None:
                out.staged += len(piece)
                continue
            kind, why = failed
            if kind == "time":
                out.failed = why
                p.left += [(x, why) for x in piece]
            elif not split:
                out.refused += piece
            elif len(piece) == 1:
                out.failed = f"git add refused it: {why}"
                p.left.append((piece[0], out.failed))
            elif out.splits >= ADD_SPLIT_CALLS or time.monotonic() >= deadline:
                out.failed = f"git add refused its batch of {len(piece)}: {why}"
                p.left += [(x, out.failed) for x in piece]
            else:
                out.splits += 1
                half = len(piece) // 2
                pieces += [piece[half:], piece[:half]]
    return out


def _remove_own_files(where: _Where, mine: list[Path]) -> None:
    """Remove this pass's own index files, and other passes' once they are older than
    twice `COMMIT_TIMEOUT`."""
    for path in mine:
        for one in (path, path.with_name(path.name + ".lock")):
            with contextlib.suppress(OSError):
                one.unlink()
    cutoff = time.time() - 2 * COMMIT_TIMEOUT
    try:
        found = list(where.own.iterdir())
    except OSError:
        return
    for path in found:
        if not path.name.startswith((f"{OWN_INDEX}.", f"{catchup.SYNC}.")):
            continue
        with contextlib.suppress(OSError):
            if path.lstat().st_mtime < cutoff:
                path.unlink()


def _drop(p: _Pass, spec: Spec, ours: list[Change], drops: dict[str, str], index: Path,
          base: _Base) -> list[Change] | None:
    """Take what prepare dropped (a rename whole; every deletion too when an added file is
    dropped) back to the base in the own index, verify, and return what is left; None
    when the pass ended."""
    gone: list[str] = []
    kept: list[Change] = []
    added = False
    for c in ours:
        why = drops.get(c.path)
        if why is None and c.old_path is not None:
            why = drops.get(c.old_path)
        if why is None:
            kept.append(c)
            continue
        p.dropped = True
        p.left.append((c.path, f"dropped: {why}"))
        gone.append(c.path)
        if c.old_path is not None:
            p.left.append((c.old_path, f"dropped with its rename to {c.path}: {why}"))
            gone.append(c.old_path)
        if c.status in ("A", "R", "C"):
            added = True
    if not gone:
        return ours
    if added:
        rest = []
        links = set()
        for c in kept:
            if c.status == "D":
                p.left.append((c.path, "held back: an added file was dropped"))
                gone.append(c.path)
                link_dir = p.behind.pop(c.path, None)
                if link_dir is not None:
                    links.add(link_dir)
            else:
                rest.append(c)
        # A link goes back with the tracked paths it replaced.
        kept = []
        for c in rest:
            if c.path in links:
                p.left.append((c.path, "held back: the tracked paths it replaced were "
                                       "held back"))
                gone.append(c.path)
            else:
                kept.append(c)
    if base.commit is None:
        args = ["rm", "--cached", "-q", "--ignore-unmatch"]
    else:
        args = ["reset", "-q", base.commit]
    _g(p, *args, "--pathspec-from-file=-", "--pathspec-file-nul", stdin_data=_stdin(gone),
       extra_env=own_index_env(index))
    still = _blobs(_staged(p, spec.paths, renames=False, base=base.tree, index=index))
    stuck = [x for x in gone if x in still]
    if stuck:
        p.end("error", "a dropped path is still staged: " + _named(stuck))
        return None
    return kept


def _commit_and_land(spec: Spec, p: _Pass, index: Path, base: _Base, ours: list[Change],
                     message: str, trailers: list[tuple[str, str]]) -> None:
    """Run the commit hooks on the own index, make the commit on the base and land it by a
    compare-and-swap of the branch; then catch the work tree's index up."""
    from moxi import files

    judged = _blobs(ours)
    env = {**own_index_env(index), COMMITTER_ENV: spec.name, "GIT_EDITOR": ":"}
    deadline = time.monotonic() + COMMIT_TIMEOUT
    message_file = p.where.own / MESSAGE
    files.atomic_write(message_file, message.encode("utf-8", "surrogateescape"))
    if trailers:
        args = ["interpret-trailers", "--in-place", "--no-divider"]
        for key, value in trailers:
            args += ["--trailer", f"{key}={value}"]
        done = _g(p, *args, str(message_file))
        if done.returncode != 0:
            raise GitFailed(("interpret-trailers",), done.returncode, done.stderr)

    if not _hook(spec, p, "pre-commit", env=env, deadline=deadline):
        return
    after = _blobs(_staged(p, (), renames=False, base=base.tree, index=index))
    for x in _sides(ours):
        if x not in after:
            p.left.append((x, "dropped by a git hook"))
            p.dropped = True
    if not after:
        p.end("refused", "a git hook left nothing to commit")
        return
    done = _g(p, "write-tree", extra_env=own_index_env(index))
    if done.returncode != 0:
        raise GitFailed(("write-tree",), done.returncode, done.stderr)
    tree = done.stdout.strip()
    if not (_hook(spec, p, "prepare-commit-msg", str(message_file), "message", env=env,
                  deadline=deadline)
            and _hook(spec, p, "commit-msg", str(message_file), env=env, deadline=deadline)):
        return
    text = _cleaned(p, message_file.read_bytes())
    if not text.strip():
        p.end("refused", "the commit message is empty after the git hooks")
        return
    files.atomic_write(message_file, text)
    parents = ["-p", base.commit] if base.commit else []
    done = _g(p, "commit-tree", tree, *parents, "-F", str(message_file),
              author=tuple(spec.author))
    if done.returncode != 0:
        raise GitFailed(("commit-tree",), done.returncode, done.stderr)
    new = done.stdout.strip()

    if not catchup.wait_index_free(p.where.git_dir, catchup.INDEX_WAIT_S):
        p.lock_busy = True
        p.end("index-busy", f"git's index lock was held for {_plain(catchup.INDEX_WAIT_S)} "
                            "s; nothing was committed")
        return
    if _head_ref(p) != base.ref:
        raise _Again
    subject = text.split(b"\n", 1)[0].decode("utf-8", "surrogateescape")
    reflog = f"commit{' (initial)' if base.commit is None else ''}: {subject}"
    with RefTransaction(p.where.top, message=reflog) as tx:
        tx.update(base.ref, new, base.commit or zero_id(p.where.top),
                  no_deref=base.ref == "HEAD")
        if not tx.prepare():
            raise _Again
        # git holds the branch's ref lock: the debt is on disk before the commit lands.
        try:
            _owe(p, spec, base, new)
        except Exception as exc:  # noqa: BLE001 - nothing lands without its debt
            tx.abort()
            p.end("error", f"the debt to the index could not be written, so nothing "
                           f"landed: {_describe(exc)}")
            return
        if not tx.commit():
            raise GitFailed(("update-ref",), 1, tx.error or "")
    p.landed = True
    p.sha = new
    committed = _blobs(changes(p.where.top, rev_range=(base.tree, new), renames=False))
    p.files = sorted(committed)
    p.unjudged = sorted(x for x, blob in committed.items()
                        if x not in judged or judged[x] != blob)
    _after_landing(spec, p, base, new)


def _after_landing(spec: Spec, p: _Pass, base: _Base, new: str) -> None:
    """Catch the work tree's index up, then run post-commit with it and git's upkeep."""
    try:
        owed = None if catchup.pay(p.where.top, p.where.git_dir, p.where.own, base.commit,
                                   new) else (f"git's index lock was held for "
                                              f"{_plain(catchup.INDEX_WAIT_S)} s")
    except Exception as exc:  # noqa: BLE001 - the commit stands; the index is owed
        owed = _describe(exc)
    if owed is None:
        with contextlib.suppress(Exception):
            # Paid: a debt left behind is settled and cleared by the next pass.
            _clear_debt(p.where.cgd, new)
    p.owed = owed
    _hook(spec, p, "post-commit", env={COMMITTER_ENV: spec.name},
          deadline=time.monotonic() + COMMIT_TIMEOUT)
    with contextlib.suppress(Exception):
        # In the foreground: `git()` ends what a git it ran left running.
        _g(p, "-c", "maintenance.autoDetach=false", "-c", "gc.autoDetach=false",
           "maintenance", "run", "--auto", "--quiet", timeout_s=COMMIT_TIMEOUT)
    words = []
    if owed is not None:
        n = len(p.files)
        words.append(f"the index of {n} committed path{'s' if n != 1 else ''} is owed: "
                     f"{owed}")
    if p.waiting:
        words.append(f"{p.waiting} more {'paths wait' if p.waiting != 1 else 'path waits'}"
                     " for the next pass")
    p.end("committed", "; ".join(words))


def _hook(spec: Spec, p: _Pass, event: str, *args: str, env: dict[str, str],
          deadline: float) -> bool:
    """Run the git hooks for `event` as `git commit` would, within what is left of
    `deadline`; their lines go to the pass's. False, with the pass ended `refused`, when
    one exits non-zero (post-commit's exit is not judged) or they run out of time."""
    left = deadline - time.monotonic()
    code: int | None = None
    lines: list[str] = []
    if left > 0:
        try:
            done = _g(p, "hook", "run", "--ignore-missing", event, "--", *args,
                      author=tuple(spec.author), extra_env=env, timeout_s=left)
            code, out = done.returncode, done.stdout + done.stderr
        except subprocess.TimeoutExpired as exc:
            out = _text(exc.stdout) + _text(exc.stderr)
        lines = [line.rstrip() for line in out.splitlines() if line.strip()]
        p.hook_lines += lines
    if code == 0 or event == "post-commit":
        return True
    if code is None:
        p.end("refused", f"the git hooks ran past {int(COMMIT_TIMEOUT)} s and were stopped")
    else:
        # A piece's line starts "repo: "; the result's line adds its own.
        first = lines[0].removeprefix("repo: ") if lines else ""
        p.end("refused", first or f"the {event} git hook exited {code}")
    return False


def _cleaned(p: _Pass, data: bytes) -> bytes:
    """The message as `git commit -F` cleans it: `commit.cleanup` when the repo sets
    `strip` or `verbatim`, else whitespace only (`git stripspace`)."""
    mode = _g(p, "config", "--get", "commit.cleanup").stdout.strip()
    if mode == "verbatim":
        return data
    args = ["stripspace", "--strip-comments"] if mode == "strip" else ["stripspace"]
    done = _g(p, *args, stdin_data=data, binary=True)
    if done.returncode != 0:
        raise GitFailed(("stripspace",), done.returncode, done.stderr)
    return done.stdout


def _size(path: Path) -> int:
    try:
        return path.lstat().st_size
    except OSError:
        return 0


def _last_line(text: str) -> str:
    lines = [x for x in (text or "").splitlines() if x.strip()]
    return lines[-1].strip() if lines else "no message"


def _text(data) -> str:
    if data is None:
        return ""
    return data.decode("utf-8", "surrogateescape") if isinstance(data, bytes) else data


def _message(spec: Spec, ours: list[Change]) -> str:
    if spec.message is None:
        n = len(ours)
        return f"{spec.name}: {n} path{'s' if n != 1 else ''}\n"
    if isinstance(spec.message, str):
        text = spec.message
    else:
        try:
            text = spec.message(tuple(ours))
        except Exception as exc:  # noqa: BLE001
            raise SpecError(f"message raised {_describe(exc)}") from None
        if not isinstance(text, str) or not text.strip():
            raise SpecError("message returned no text")
    return text.rstrip("\n") + "\n"


def _trailers(spec: Spec, ours: list[Change], since: float | None) -> list[tuple[str, str]]:
    if spec.trailers is None:
        return []
    fn = _load(spec.trailers, "trailers")
    try:
        got = list(fn(tuple(ours), since) or ())
    except Exception as exc:  # noqa: BLE001
        raise SpecError(f"trailers raised {_describe(exc)}") from None
    out = []
    for item in got:
        try:
            key, value = item
        except (TypeError, ValueError):
            raise SpecError(f"trailers gave {item!r}, not a (key, value) pair") from None
        key, value = str(key), str(value)
        if not _TRAILER_KEY.fullmatch(key) or "\n" in value or not value.strip():
            raise SpecError(f"trailer {key}: {value!r}: a key is letters, digits and '-', "
                            "a value one non-empty line")
        out.append((key, value))
    return out


# -- the push part ------------------------------------------------------------------------

def _push_part(spec: Spec, p: _Pass, state: dict) -> None:
    """Push each branch of the push set that is ahead: the branch HEAD is on, every
    branch with a failed push in the state entry, and every branch with a piece size."""
    open_branches = sorted(set(state.get("push") or {}) | set(_draining(state)))
    head = _g(p, "symbolic-ref", "-q", "HEAD")
    current = None
    if head.returncode == 0 and head.stdout.strip().startswith("refs/heads/"):
        current = head.stdout.strip()[len("refs/heads/"):]
    else:
        p.detached = True
    branches = ([current] if current else []) + [b for b in open_branches if b != current]
    remotes: list[str] | None = None
    pushed_sha = state.get("pushed_sha") or {}
    for b in branches:
        if spec.push is None:
            _push_clear(p, b, state)
            if b in pushed_sha:
                p.pushed_sha[b] = None
            continue
        tip = _g(p, "rev-parse", "-q", "--verify", f"refs/heads/{b}")
        if tip.returncode != 0:
            _push_clear(p, b, state)
            if b in pushed_sha:
                p.pushed_sha[b] = None
            continue
        tip_sha = tip.stdout.strip()
        if remotes is None:
            remotes = _g(p, "remote").stdout.split()
        r = spec.push
        if r not in remotes:
            error = f"remote {r} is not configured"
            p.push_errors.append(f"{b}: {error}")
            p.push_state[b] = {"error": error}
            p.push_records[b] = (
                f"repo: {spec.name} can't push {b}: {error}",
                f"add the remote {r} to {p.where.top}, or save the spec without push")
            continue
        count = _g(p, "rev-list", "--count", f"refs/remotes/{r}/{b}..refs/heads/{b}")
        if count.returncode == 0 and count.stdout.strip() == "0":
            _push_clear(p, b, state, level=True)
            continue
        if count.returncode != 0 and tip_sha and pushed_sha.get(b) == tip_sha:
            # No tracking ref (a push-only remote): the last push sent this very commit.
            _push_clear(p, b, state, level=True)
            continue
        failed_at = ((state.get("push") or {}).get(b) or {}).get("failed_at")
        if failed_at is not None and _now() - failed_at < spec.push_backoff_s:
            continue
        _push_one(spec, p, _piece(p, state, r, b, tip_sha))


def _pushable(spec: Spec) -> bool:
    """Whether the spec's push fields can be read, so the push part can run even when
    another field is wrong."""
    backoff = spec.push_backoff_s
    return ((spec.push is None or (isinstance(spec.push, str)
                                   and bool(_REMOTE.fullmatch(spec.push))))
            and isinstance(backoff, (int, float)) and not isinstance(backoff, bool))


def _push_clear(p: _Pass, branch: str, state: dict, *, level: bool = False) -> None:
    """Forget a branch's failed push and its record; with `level` (the branch is level with
    its remote) its piece size goes and a raised limit stays, else its whole entry goes."""
    if branch in (state.get("push") or {}):
        p.push_state[branch] = None
    p.push_records[branch] = None
    if branch in (state.get("push_step") or {}):
        p.push_step[branch] = _step_entry(None, _steps(state, branch)[1]) if level else None


def _draining(state: dict) -> list[str]:
    """The branches the state entry holds a piece size for: they go up in pieces until
    level, whichever branch HEAD is on."""
    return [b for b in (state.get("push_step") or {}) if _steps(state, b)[0] is not None]


def _steps(state: dict, branch: str) -> tuple[int | None, int]:
    """A branch's piece size in candidates (None: the whole branch), and how many times
    the limit of a piece that can't be cut has been doubled."""
    entry = (state.get("push_step") or {}).get(branch)
    if not isinstance(entry, dict):
        return None, 0
    step, slow = entry.get("step"), entry.get("slow")
    step = step if type(step) is int and step >= 1 else None
    slow = min(slow, MAX_SLOW) if type(slow) is int and slow > 0 else 0
    return step, slow


def _step_entry(step: int | None, slow: int) -> dict | None:
    """The state entry of a piece size and a raised limit; None when it holds neither."""
    out: dict = {}
    if step is not None:
        out["step"] = step
    if slow:
        out["slow"] = slow
    return out or None


@dataclass
class _Piece:
    """What one push of a branch sends: `sha`, the `n`-th of the `candidates` that can each
    be pushed as a fast-forward from `base` (the remote-tracking ref's sha), or the tip
    when there are none."""

    remote: str
    branch: str
    tip: str
    base: str | None
    candidates: list[str]
    step: int | None
    slow: int
    n: int
    sha: str

    @property
    def whole(self) -> bool:
        """Whether the piece is the branch's tip, pushed as `refs/heads/<b>`."""
        return not self.candidates or self.sha == self.candidates[-1]

    @property
    def limit_s(self) -> float:
        """How long the push may take: `PUSH_TIMEOUT`, doubled `slow` times for a piece
        that can't be cut, up to `MAX_PUSH_TIMEOUT`."""
        if self.n > 1:
            return PUSH_TIMEOUT
        return min(PUSH_TIMEOUT * 2 ** self.slow, MAX_PUSH_TIMEOUT)


def _piece(p: _Pass, state: dict, remote: str, branch: str, tip: str) -> _Piece:
    step, slow = _steps(state, branch)
    base = _g(p, "rev-parse", "-q", "--verify", f"refs/remotes/{remote}/{branch}")
    base_sha = base.stdout.strip() if base.returncode == 0 else ""
    candidates = _candidates(p, base_sha, branch) if base_sha else []
    n = (min(step, len(candidates)) if step else len(candidates)) if candidates else 1
    return _Piece(remote, branch, tip, base_sha or None, candidates, step, slow, n,
                  candidates[n - 1] if candidates else tip)


def _candidates(p: _Pass, base: str, branch: str) -> list[str]:
    """The commits on the branch's first-parent line that descend from `base`, oldest
    first, each a fast-forward from it; empty when `base` is not an ancestor."""
    done = _g(p, "rev-list", "--reverse", "--first-parent", "--ancestry-path",
              f"{base}..refs/heads/{branch}")
    return done.stdout.split() if done.returncode == 0 else []


def _count(p: _Pass, *revs: str) -> int | None:
    done = _g(p, "rev-list", "--count", *revs)
    try:
        return int(done.stdout.strip()) if done.returncode == 0 else None
    except ValueError:
        return None


def _commits(n: int | None) -> str:
    """`1 commit`, `3 commits`; `its commits` when the count isn't known."""
    if n is None:
        return "its commits"
    return f"{n} commit" if n == 1 else f"{n} commits"


def _push_one(spec: Spec, p: _Pass, piece: _Piece) -> None:
    remote, branch = piece.remote, piece.branch
    src = f"refs/heads/{branch}" if piece.whole else piece.sha
    trace = p.where.cgd / OWN_DIR / TRACE
    trace.unlink(missing_ok=True)
    began = _now()
    try:
        # git's own messages in English, so a dropped connection reads as one; its trace2
        # events name the pre-push hook and how it ended.
        done = _g(p, "push", "-q", remote, f"{src}:refs/heads/{branch}",
                  timeout_s=piece.limit_s,
                  extra_env={"GIT_TRACE2_EVENT": str(trace), "LC_ALL": "C"})
        code, out = done.returncode, done.stdout + done.stderr
    except subprocess.TimeoutExpired as exc:
        code, out = None, _text(exc.stdout) + _text(exc.stderr)
    took = _now() - began
    events = _trace_events(trace)
    trace.unlink(missing_ok=True)
    lines = [line.rstrip() for line in out.splitlines() if line.strip()]
    if code == 0:
        said = [x for x in lines if not x.startswith("remote:")]
        p.push_lines += said
        _landed(p, piece, piece.tip if piece.whole else piece.sha, said, took=took)
        return
    if events and not _push_started(events):
        _not_started(spec, p, piece, code, lines)
        return
    _judge(spec, p, piece, code, lines, hook=_pre_push(events))


def _trace_events(trace: Path) -> list[dict]:
    """git's trace2 events in the file `trace`; none when it can't be read."""
    try:
        text = trace.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    out = []
    for line in text.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            out.append(event)
    return out


def _push_started(events: list[dict]) -> bool:
    """Whether a `git push` is among the gits that wrote `events`. Without one, only the
    read of the user's ssh before the push ran, and git didn't answer it."""
    return any(event.get("event") == "start" and "push" in (event.get("argv") or ())
               for event in events)


def _not_started(spec: Spec, p: _Pass, piece: _Piece, code: int | None,
                 lines: list[str]) -> None:
    """A push `git()` didn't start, since git gave no answer about the user's ssh: a failed
    push that says nothing about the remote or the piece's size."""
    how = (f"gave no answer within {int(piece.limit_s)} s" if code is None
           else f"was ended (exit {code})")
    _failed(spec, p, piece, f"the push was not started: git {how} when asked for the repo's "
                            "core.sshCommand", lines,
            fix=f"see whether git answers: git -C {quote_arg(p.where.top)} config --get "
                f"core.sshCommand; the first pass after {_plain(spec.push_backoff_s)} s tries "
                "again")


def _pre_push(events: list[dict]) -> int | str | None:
    """How the push's pre-push hook ended, from git's trace2 events: its exit code,
    "killed" when it started and never ended (the push ran out of time while it ran), or
    None when no pre-push hook ran or there are no events."""
    push, child, out = None, None, None
    for event in events:
        # Other gits write here too, under their own sids: the read of the user's ssh
        # before the push, and what the hook runs, a push of its own included. The first
        # pre-push hook started is the push's, or that of a submodule it pushes first
        # (`push.recurseSubmodules=on-demand`), whose refusal stops the push as well.
        if (child is None and event.get("event") == "child_start"
                and event.get("child_class") == "hook"
                and event.get("hook_name") == "pre-push"):
            push, child, out = event.get("sid"), event.get("child_id"), "killed"
        elif (event.get("event") == "child_exit" and child is not None
                and (event.get("sid"), event.get("child_id")) == (push, child)):
            code = event.get("code")
            out = code if type(code) is int else None
    return out


def _landed(p: _Pass, piece: _Piece, reached: str, said: list[str], *,
            took: float | None) -> None:
    """The remote holds the piece, or more, up to `reached`. `took` is how long a push that
    exited 0 ran, the only evidence the step grows or the limit comes down by; None for a
    failed push whose piece the remote holds all the same. A piece short of the tip goes
    in `pushed_part` with the commits it sent from the tracking ref and those left."""
    branch = piece.branch
    p.push_state[branch] = None
    p.push_records[branch] = None
    p.hook_lines += said
    step, slow = piece.step, piece.slow
    if took is not None:
        if slow and took < PUSH_TIMEOUT * 2 ** (slow - 1) / 2:
            slow -= 1
        if step is not None and not piece.whole and took < PUSH_TIMEOUT / 2:
            step *= 2
    if reached == piece.tip:
        p.pushed.append(branch)
        p.pushed_at[branch] = _now()
        if piece.tip:
            p.pushed_sha[branch] = piece.tip
        step = None
    elif piece.base:
        sent = _count(p, reached, f"^{piece.base}")
        left = _count(p, piece.tip, f"^{reached}")
        if sent is not None and left is not None:
            p.pushed_part.append((branch, sent, left))
    if (step, slow) != (piece.step, piece.slow):
        p.push_step[branch] = _step_entry(step, slow)


#: The lines git prints when the connection broke mid-push (with `LC_ALL=C`).
BREAKS = ("RPC failed", "the remote end hung up unexpectedly", "unexpected disconnect",
          "early EOF")


def _judge(spec: Spec, p: _Pass, piece: _Piece, code: int | None, lines: list[str], *,
           hook: int | str | None) -> None:
    """A push that didn't exit 0, judged against the remote's tip as `ls-remote` gives it.
    The tracking ref moves to that tip when it is on the branch and is not the tracking
    ref's sha. `hook` is how the pre-push hook ended (`_pre_push`)."""
    remote, branch, base = piece.remote, piece.branch, piece.base
    said = [x for x in lines if not x.startswith("remote:")]
    answer = _probe(p, remote, branch)
    if answer is None:
        if hook == "killed":
            error = (f"the pre-push hook ran past {int(piece.limit_s)} s, and {remote} did "
                     "not answer ls-remote after")
        elif type(hook) is int and hook != 0:
            error = _refused(lines, hook)
        else:
            error = (f"{remote} did not answer within {int(piece.limit_s)} s, nor to "
                     "ls-remote after" if code is None else _push_reason(lines, code))
        _failed(spec, p, piece, error, lines)
        return
    on_branch = bool(answer) and _ancestor(p, answer, f"refs/heads/{branch}")
    moved = on_branch and base is not None and answer != base
    if moved:
        _g(p, "update-ref", f"refs/remotes/{remote}/{branch}", answer, base)
    if on_branch and _ancestor(p, piece.sha, answer):
        _landed(p, piece, answer, said, took=None)
        return
    if moved:
        p.push_state[branch] = None
        p.push_records[branch] = None
        p.hook_lines += said
        return
    if type(hook) is int and hook != 0:
        _failed(spec, p, piece, _refused(lines, hook), lines)
        return
    why = ("hook" if hook == "killed" and code is None else "timeout" if code is None
           else "broke" if any(m in x for x in lines for m in BREAKS) else None)
    if why and (not answer or on_branch):
        _too_big(spec, p, piece, lines, held=answer if on_branch else base, why=why)
        return
    error = (f"{remote} did not answer within {int(piece.limit_s)} s" if code is None
             else _push_reason(lines, code))
    _failed(spec, p, piece, error, lines)


def _refused(lines: list[str], code: int) -> str:
    """A pre-push hook's refusal in one line: its own first line (a Moxi gate's `repo:`
    line first), or its exit code when it printed none."""
    own = [x for x in lines if not x.startswith("error: failed to push some refs")]
    picks = [x for x in own if x.startswith("repo:")][:1] or own[:1]
    return ("the pre-push hook refused the push: " + picks[0].strip() if picks
            else f"the pre-push hook refused the push (exit {code})")


def _probe(p: _Pass, remote: str, branch: str) -> str | None:
    """The sha the remote's branch is at; "" when the remote answered and has no such
    branch; None when it didn't answer within `DEFAULT_TIMEOUT` or `ls-remote` failed."""
    try:
        done = _g(p, "ls-remote", remote, f"refs/heads/{branch}")
    except subprocess.TimeoutExpired:
        return None
    if done.returncode != 0:
        return None
    for line in done.stdout.splitlines():
        sha, _, ref = line.partition("\t")
        if ref.strip() == f"refs/heads/{branch}":
            return sha.strip()
    return ""


def _ancestor(p: _Pass, older: str, newer: str) -> bool:
    """Whether `older` is a commit here and `newer` is it or descends from it."""
    return _g(p, "merge-base", "--is-ancestor", older, newer).returncode == 0


def _failed(spec: Spec, p: _Pass, piece: _Piece, error: str, lines: list[str], *,
            fix: str | None = None) -> None:
    """A failed push a person can act on: written for the backoff, with its record, whose
    way on is `fix` where given."""
    remote, branch = piece.remote, piece.branch
    p.push_errors.append(f"{branch}: {error}" if branch else error)
    p.push_state[branch] = {"failed_at": _now(), "error": error, "lines": lines[-20:]}
    p.push_records[branch] = (
        f"repo: {spec.name} push of {branch} to {remote} failed: {error}"
        + "".join(f"\n  {x}" for x in lines[-20:]),
        fix or f"fix the remote or what refused the push; the first pass after "
        f"{_plain(spec.push_backoff_s)} s tries again (moxi repo commit {quote_arg(p.where.top)})")


def _by_hand(spec: Spec, p: _Pass, piece: _Piece) -> str:
    """The way on for a push that ran out of `MAX_PUSH_TIMEOUT`: the command that pushes
    the branch once by hand, which has no time limit and runs the same hooks."""
    remote, branch = piece.remote, piece.branch
    ref = f"refs/heads/{branch}"
    return (f"push it once by hand, which has no time limit: git -C "
            f"{quote_arg(p.where.top)} push {quote_arg(remote)} {quote_arg(f'{ref}:{ref}')}; "
            f"the first pass after {_plain(spec.push_backoff_s)} s then finds it sent")


def _too_big(spec: Spec, p: _Pass, piece: _Piece, lines: list[str], *, held: str | None,
             why: str) -> None:
    """A piece that ran out of time (`why` "timeout", or "hook" while the pre-push hook
    ran), or whose connection broke ("broke"), while the remote answered and didn't take
    it; `held` is the remote's tip when it is on the branch. A piece of several
    candidates: the next try sends half as many. One that can't be cut: the next try
    waits twice as long, up to `MAX_PUSH_TIMEOUT`, and at that limit the record opens,
    giving the command to push the branch once by hand (`_by_hand`).
    Below it the failure is written for the backoff and the doctor's warn row only."""
    remote, branch, limit = piece.remote, piece.branch, int(piece.limit_s)
    sent = _count(p, piece.sha, f"^{held}") if held else None
    what = f"{_commits(sent)} of {branch}" if sent is not None else branch
    what = {"broke": f"{remote} dropped the push of {what}",
            "hook": f"the pre-push hook ran past {limit} s judging {what}",
            }.get(why, f"{remote} did not answer within {limit} s while sending {what}")
    if piece.n > 1:
        step = max(1, piece.n // 2)
        then = _count(p, piece.candidates[step - 1], f"^{piece.base}")
        p.push_step[branch] = _step_entry(step, piece.slow)
        error = f"{what}; the next try sends {_commits(then)}"
    elif piece.slow < MAX_SLOW:
        p.push_step[branch] = _step_entry(piece.step, piece.slow + 1)
        error = f"{what}; the next try waits up to {int(PUSH_TIMEOUT * 2 ** (piece.slow + 1))} s"
    else:
        _failed(spec, p, piece, what, lines, fix=_by_hand(spec, p, piece))
        return
    p.push_errors.append(f"{branch}: {error}")
    p.push_state[branch] = {"failed_at": _now(), "error": error, "lines": lines[-20:]}
    p.push_records[branch] = None


def _push_reason(lines: list[str], code: int) -> str:
    """The failed push in one line: a git hook's refusal, else git's rejection, else its
    error, with the remote's first message."""
    picks = [x for x in lines if x.startswith("repo:")][:1]
    if not picks:
        picks = [x.strip() for x in lines if x.lstrip().startswith("!")][:1]
    if not picks:
        picks = [x for x in lines if x.startswith(("fatal:", "error:"))][:1]
    remote = [x for x in lines if x.startswith("remote:") and x[7:].strip()][:1]
    return "; ".join(picks + remote) or (lines[-1] if lines else f"git push exited {code}")


# -- the record part ----------------------------------------------------------------------

def _behind_links(p: _Pass, held, now: float) -> dict:
    """Folder -> `since`, `paths` (the first `NAMED`) and `count` of the tracked paths
    under it a landed commit removed because the folder is now a link: those of this pass,
    and those `held` from before while each folder is still a link."""
    out = {link_dir: item for link_dir, item in (held or {}).items()
           if isinstance(item, dict) and _still_a_link(p.where.top, link_dir)}
    if not p.landed:
        return out
    grouped: dict[str, list[str]] = {}
    for path, link_dir in p.behind.items():
        grouped.setdefault(link_dir, []).append(path)
    for link_dir, paths in grouped.items():
        item = out.get(link_dir) or {}
        named = sorted({*(item.get("paths") or []), *paths})
        out[link_dir] = {"since": item.get("since", now), "paths": named[:NAMED],
                       "count": int(item.get("count") or 0) + len(paths)}
    return out


def _record_part(p: _Pass, spec: Spec | None, old: dict) -> None:
    """The state file first, then the doctor records, then the sweep of this repo."""
    now = _now()
    status = p.status or "error"
    conclusive = status in CONCLUSIVE
    entry = json.loads(json.dumps(old)) if old else {}
    if p.released:
        entry.pop("stranded", None)
    entry["last"] = {"status": status, "detail": p.detail, "time": now, "sha": p.sha,
                     "line": p.result().line()}
    if status == "refused":
        entry.setdefault("refused_since", now)
        entry["refused_passes"] = int(entry.get("refused_passes") or 0) + 1
    elif conclusive:
        entry.pop("refused_since", None)
        entry.pop("refused_passes", None)
    if status == "error":
        entry.setdefault("error_since", now)
        entry["error_passes"] = int(entry.get("error_passes") or 0) + 1
    elif conclusive:
        entry.pop("error_since", None)
        entry.pop("error_passes", None)
    if status == "index-busy" and p.lock_busy:
        entry.setdefault("index_busy_since", now)
        entry["index_busy_passes"] = int(entry.get("index_busy_passes") or 0) + 1
    elif conclusive:
        entry.pop("index_busy_since", None)
        entry.pop("index_busy_passes", None)
    if conclusive:
        before = entry.get("left") or {}
        entry["left"] = {path: {"since": (before.get(path) or {}).get("since", now),
                                "why": why} for path, why in p.left}
        links = _behind_links(p, entry.get("behind_link"), now)
        if links:
            entry["behind_link"] = links
        else:
            entry.pop("behind_link", None)
    push = dict(entry.get("push") or {})
    for branch, value in p.push_state.items():
        if value is None:
            push.pop(branch, None)
            continue
        # A branch's push failing keeps one `since`, when its first failure in a row was
        # seen, beside its latest; the entry goes once a push of it clears, so the state
        # holds one entry per failing branch however long it fails. An entry an older repo
        # wrote has no `since`, and gets none until it clears: when it began isn't known.
        # A run begins at its first failure's own time, which a slow push leaves well
        # before the pass ends; a failure with no time of its own begins it now.
        before = push.get(branch)
        if before is None:
            value = {**value, "since": value.get("failed_at", now)}
        elif "failed_at" not in value:
            value = {**before, **value}
        elif "since" in before:
            value = {**value, "since": before["since"]}
        push[branch] = value
    entry["push"] = push
    steps = dict(entry.get("push_step") or {})
    for branch, value in p.push_step.items():
        if value:
            steps[branch] = value
        else:
            steps.pop(branch, None)
    if steps:
        entry["push_step"] = steps
    else:
        entry.pop("push_step", None)
    pushed_sha = dict(entry.get("pushed_sha") or {})
    pushed_at = dict(entry.get("pushed_at") or {})
    for branch, sha in p.pushed_sha.items():
        if sha is None:
            pushed_sha.pop(branch, None)
            pushed_at.pop(branch, None)
        else:
            pushed_sha[branch] = sha
    pushed_at.update(p.pushed_at)
    for name, value in (("pushed_sha", pushed_sha), ("pushed_at", pushed_at)):  # noqa: MX7 -- state keys, not shown text
        if value:
            entry[name] = value
        else:
            entry.pop(name, None)
    _change_state(p.where.cgd, lambda specs: specs.__setitem__(p.name, entry))

    ledger = _records.ledger()
    key = _records.commit_key(p.where.cgd, p.name)
    stale = (status == "index-busy"
             and int(entry.get("index_busy_passes") or 0) >= STALE_INDEX_PASSES)
    # A pass that saw nothing conclusive still writes the lines its pushes printed.
    if conclusive or stale or p.push_lines:
        text = _commit_text(p, entry, stale=stale)
        if text:
            _records.open_record(key, cgd=p.where.cgd, kind="commit",
                                 subject={"spec": p.name}, text=text,
                                 fix=_commit_fix(p, stale=stale))
        elif key in ledger:
            _records.close_record(key)
    if p.paid_spec and not (p.paid_spec == p.name and (conclusive or stale or p.push_lines)):
        # The pass paid a debt: the open record of the spec whose commit it was closes.
        paid = _records.commit_key(p.where.cgd, p.paid_spec)
        if paid in ledger:
            _records.close_record(paid)
    for branch, value in sorted(p.push_records.items()):
        pkey = _records.push_key(p.where.cgd, p.name, branch)
        if value is None:
            if pkey in ledger:
                _records.close_record(pkey)
        else:
            _records.open_record(pkey, cgd=p.where.cgd, kind="push",
                                 subject={"spec": p.name, "branch": branch},
                                 text=value[0], fix=value[1])
    _index(p.where)
    _records.sweep(p.where.cgd)


def _passes(n: int) -> str:
    """`1 pass`, `2 passes`."""
    return f"{n} pass" if n == 1 else f"{n} passes"


def _lock_dir(p: _Pass) -> Path:
    """The git dir whose index lock held the pass."""
    return (p.lock_at or p.where).git_dir


def _commit_text(p: _Pass, entry: dict, *, stale: bool) -> str | None:
    """The commit record's text, or None when the pass has none of its conditions."""
    if stale:
        since = entry.get("index_busy_since")
        return (f"repo: {p.name}: git's index lock {_lock_dir(p) / 'index.lock'} has "
                f"been held for {_passes(int(entry['index_busy_passes']))} in a row, since "
                f"{times.near(since, now=_now()) if since else 'unknown'}")
    if p.owed is not None:
        n = len(p.files)
        text = (f"repo: {p.name}: commit {(p.sha or '')[:7]}'s {n} path{'s' if n != 1 else ''} "
                f"{'are' if n != 1 else 'is'} behind in the index; a plain git commit now "
                f"would undo {'them' if n != 1 else 'it'} ({p.owed})")
        return text + "".join(f"\n  {x}" for x in p.hook_lines[:40])
    if not (p.status in ("refused", "error") or p.dropped or p.unjudged or p.hook_lines):
        return None
    text = p.result().line()
    if p.status == "refused":
        # The count is the spec's own (`refused_passes`), said once where it shows.
        since = entry.get("refused_since")
        text += f" (refused since {times.near(since, now=_now()) if since else 'unknown'})"
    lines = p.hook_lines[:40]
    text += "".join(f"\n  {x}" for x in lines)
    if len(p.hook_lines) > len(lines):
        text += f"\n  and {len(p.hook_lines) - len(lines)} more lines"
    return text


def _commit_fix(p: _Pass, *, stale: bool) -> str:
    if p.owed is not None and not stale:
        return (f"if no git is running in {p.where.top}, remove "
                f"{p.where.git_dir / 'index.lock'}; the next pass catches the index up")
    if stale:
        return (f"if no git is running in {(p.lock_at or p.where).top}, remove "
                f"{_lock_dir(p) / 'index.lock'}")
    return (f"the spec's next pass that commits cleanly clears this; to forget the spec: "
            f"moxi repo specs remove {quote_arg(p.where.top)} {p.name}")


def _index(where: _Where) -> None:
    """Put the repo in repo's index, when it isn't there yet."""
    from moxi_repo import api, gitconf

    if _records.key_of(where.cgd) in api.indexed():
        return
    try:
        api._index_put(gitconf.resolve(where.top))
    except gitconf.NotARepo:
        pass


# -- what the sweep asks ------------------------------------------------------------------

def spec_gone(cgd, kind: str, subject: dict) -> str | None:
    """Why a spec or push key's subject is gone, or None while it stands: the spec is
    neither saved nor in the repo's state file; a saved spec's `push` is unset; a push
    record's branch no longer exists."""
    name = subject.get("spec") or ""
    saved = _config_specs(cgd).get(name)
    if saved is None and name not in read_state(cgd)["specs"]:
        return "its spec is neither saved nor in the repo's state file"
    if kind == "push":
        if saved is not None and not _one(saved, "push"):
            return "its saved spec no longer pushes"
        branch = subject.get("branch") or ""
        done = git(cgd, f"--git-dir={cgd}", "rev-parse", "-q", "--verify",
                   f"refs/heads/{branch}")
        if done.returncode != 0:
            return "its branch is gone"
    return None


def clear_gone(cgd) -> list:
    """Clear each spec or push key of the repo whose subject is gone, under the committer's
    lock: taken try-once, and when another pass holds it the keys are left for later.
    Returns the sweep's findings for what was cleared."""
    cgd = Path(cgd)
    if _records.key_of(cgd) in _held_here():
        return _clear_gone(cgd)
    where = _Where(cgd, cgd, cgd)
    with _locked(where, 0) as held:
        if not held:
            return []
        return _clear_gone(cgd)


def _clear_gone(cgd: Path) -> list:
    want = _records.key_of(cgd)
    found = []
    for key, entry in sorted(_records.ledger().items()):
        if entry.get("cgd") != want or entry.get("kind") not in ("commit", "push"):
            continue
        subject = entry.get("subject") or {}
        why = spec_gone(cgd, entry["kind"], subject)
        if why:
            _records.close_record(key)
            found.append(_records.Finding(key, "clear", why, want, subject))
    return found


# -- reading ------------------------------------------------------------------------------

def listing(root) -> list[dict]:
    """The repo's saved specs and the specs that ran without being saved, each with its
    last result, as `moxi repo specs --json` prints them. `push` holds each branch whose
    last push failed, with that failure's `failed_at` and `error` and the `since` of the
    run of failures it ends (absent when not known); `push_step` each branch's piece size
    (`{"step": n, "slow": k}`, each key only when set); `pushed` each branch's last pushed
    commit, and `pushed_at` when the committer last pushed each branch. `behind_link`
    holds each folder now a link whose tracked paths a commit removed, with `since`, the
    first `NAMED` of those `paths` and their `count`.

    Three runs of passes outlast the passes after them that aren't conclusive, each as
    when it began and how many passes it has lasted, both None when it isn't running:
    refused passes (`refused_since`, `refused_passes`) and error passes (`error_since`,
    `error_passes`), each ended by a conclusive pass of another status, and index-busy
    passes (`index_busy_since`, `index_busy_passes`), ended by any conclusive pass.
    `index_stale` is true once the index-busy run has lasted `STALE_INDEX_PASSES` passes,
    when the commit record names git's held index lock."""
    where = _where(root)
    saved = _config_specs(where.cgd)
    state = read_state(where.cgd)["specs"]
    keys = _records.ledger()
    want = _records.key_of(where.cgd)
    out = []
    for name in sorted(set(saved) | set(state)):
        entry = state.get(name) or {}
        item: dict = {"name": name, "saved": name in saved, "spec": None, "problem": None,
                      "last": entry.get("last"), "refused_since": entry.get("refused_since"),
                      "refused_passes": entry.get("refused_passes"),
                      "error_since": entry.get("error_since"),
                      "error_passes": entry.get("error_passes"),
                      "index_busy_since": entry.get("index_busy_since"),
                      "index_busy_passes": entry.get("index_busy_passes"),
                      "index_stale": int(entry.get("index_busy_passes") or 0)
                      >= STALE_INDEX_PASSES,
                      "push": entry.get("push") or {},
                      "push_step": entry.get("push_step") or {},
                      "pushed": entry.get("pushed_sha") or {},
                      "pushed_at": entry.get("pushed_at") or {},
                      "left": entry.get("left") or {},
                      "behind_link": entry.get("behind_link") or {},
                      "records": sorted(k for k, v in keys.items() if v.get("cgd") == want
                                        and (v.get("subject") or {}).get("spec") == name
                                        and v.get("kind") in ("commit", "push"))}
        if name in saved:
            try:
                spec = _from_section(where.top, name, saved[name])
                item["spec"] = {"paths": list(spec.paths), "author": list(spec.author),
                                "min_interval_s": spec.min_interval_s, "message": spec.message,
                                "trailers": spec.trailers, "prepare": spec.prepare,
                                "push": spec.push, "push_backoff_s": spec.push_backoff_s,
                                "max_bytes": spec.max_bytes, "doc": spec.doc,
                                "timer": spec.timer}
            except SpecError as exc:
                item["problem"] = str(exc)
        out.append(item)
    return out


def head_branch(top) -> str | None:
    """The branch the work tree at `top` has checked out, or None when HEAD is detached
    or can't be read."""
    done = git(top, "symbolic-ref", "-q", "HEAD")
    ref = done.stdout.strip()
    return ref[len("refs/heads/"):] if done.returncode == 0 and ref.startswith(
        "refs/heads/") else None


def unpushed(top, remote: str, failed, *, head: str | None) -> list[dict]:
    """The branches a spec that pushes to `remote` has commits on that `remote` lacks:
    the branch `head` names, then each branch in `failed` (those whose last push failed,
    or that go up in pieces) A to Z. Each is `{"branch", "ahead"}`, `ahead` how many commits on it are not on the
    remote's branch, or None when it was never pushed there. A branch that no longer
    exists, or has nothing to push, is not listed."""
    out = []
    for branch in ([head] if head else []) + sorted(b for b in failed if b != head):
        if git(top, "rev-parse", "-q", "--verify",
               f"refs/heads/{branch}").returncode != 0:
            continue
        count = git(top, "rev-list", "--count",
                    f"refs/remotes/{remote}/{branch}..refs/heads/{branch}")
        if count.returncode != 0:
            out.append({"branch": branch, "ahead": None})
        elif int(count.stdout.strip() or 0):
            out.append({"branch": branch, "ahead": int(count.stdout.strip())})
    return out


__all__ = ["Spec", "CommitResult", "PrepareContext", "Prepared", "SpecError", "commit",
           "commit_saved", "save_spec", "remove_spec", "saved_spec", "saved_names",
           "spec_problem", "spec_gone", "clear_gone", "listing", "read_state", "head_branch",
           "unpushed", "STATUSES",
           "CONCLUSIVE", "COMMITTER_ENV"]
