"""A small git helper: `git()` with a timeout and no prompts, `changes()` and
`literal_pathspec()`.

`git(root, *args)` runs `git -C <root> <args>` through `moxi.git.run`, so a git that
hangs is killed with everything it started. It never waits on a person: the terminal
prompt is off (`GIT_TERMINAL_PROMPT=0`) and ssh runs in batch mode for every command
(`GIT_SSH_COMMAND="ssh -o BatchMode=yes"`), unless the user set their own ssh: the
environment's `GIT_SSH_COMMAND` or `GIT_SSH`, or, for a command that reaches a remote
(`push`, `fetch`, `ls-remote` and the like), the repo's `core.sshCommand`, read with one
`git config` call before it, inside the same time limit; when git doesn't answer that
read, the command isn't started. With `clean_env` (the default) it first drops git's
local variables (`GIT_DIR`, `GIT_INDEX_FILE` and the rest of `moxi.git.LOCAL_VARS`, the
two that carry settings included) and the four global pathspec variables, so a call made
from inside a git hook acts on the repo it names, and pathspecs read as git's defaults.
It never sets a pathspec variable.

`changes(root, staged=True | rev_range=(a, b), paths=(), index=None, base=None)` lists
what changed, from git's `-z` output, with each path exactly as git gave it. Every path
handed to git is written in its literal form, `literal_pathspec(path)`, so `[`, `*`, `?`
and a leading `:` in a file name are plain characters.

`own_index_env(index)` is the environment a git acting on an index file of its own gets:
`GIT_INDEX_FILE` names the file, and `GIT_CONFIG_COUNT` carries `OWN_INDEX_CONFIG`, after
the entries the caller's environment already sets, so no git run with it, nor a git a hook
of it starts, runs automatic maintenance or splits the index.

`RefTransaction` drives one `git update-ref --stdin` transaction a line at a time:
`start`, `update` or `verify`, `prepare`, then `commit` or `abort`.
"""

from __future__ import annotations

import contextlib
import errno
import os
import queue
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

DEFAULT_TIMEOUT = 30.0
#: The most paths, and the most bytes of path text, a list given to git in argv may hold.
#: A longer list goes on stdin, on the commands that take one there.
MAX_PATHS = 64
MAX_PATH_BYTES = 8 * 1024

#: The config every git run with `own_index_env` gets: no automatic maintenance, and the
#: index written whole.
OWN_INDEX_CONFIG = (("gc.auto", "0"), ("maintenance.auto", "false"),
                    ("core.splitIndex", "false"))


def local_env_vars() -> tuple[str, ...]:
    """The variables that tie a git to one repository or one call: the core's list."""
    from moxi import git as core

    return core.LOCAL_VARS


def _added(author: tuple[str, str] | None, extra: dict[str, str] | None, *,
           batch_ssh: bool) -> dict[str, str]:
    """What repo adds to the environment the core builds; `extra` wins over the rest."""
    from moxi import git as core

    added = {}
    if batch_ssh and not os.environ.get("GIT_SSH_COMMAND") and not os.environ.get("GIT_SSH"):
        added["GIT_SSH_COMMAND"] = core.BATCH_SSH
    if author is not None:
        name, email = author
        added.update(GIT_AUTHOR_NAME=name, GIT_AUTHOR_EMAIL=email,
                     GIT_COMMITTER_NAME=name, GIT_COMMITTER_EMAIL=email)
    return {**added, **(extra or {})}


def git_env(*, clean_env: bool = True, author: tuple[str, str] | None = None,
            extra: dict[str, str] | None = None, batch_ssh: bool = True) -> dict[str, str]:
    """The environment `git()` gives git. `GIT_SSH_COMMAND` is set to `ssh -o
    BatchMode=yes` only with `batch_ssh` and when the environment sets neither it nor
    `GIT_SSH`."""
    from moxi import git as core

    return core.env(extra_env=_added(author, extra, batch_ssh=batch_ssh),
                    clean_env=clean_env, keep_config=False)


def own_index_env(index: str | os.PathLike, *,
                  env: dict[str, str] | None = None) -> dict[str, str]:
    """The variables a git acting on the index file `index` gets, for `git()`'s
    `extra_env`: `GIT_INDEX_FILE`, and `OWN_INDEX_CONFIG` as `GIT_CONFIG_KEY_<n>` and
    `GIT_CONFIG_VALUE_<n>` entries numbered after the `GIT_CONFIG_COUNT` entries `env`
    (default `os.environ`) already sets, with `GIT_CONFIG_COUNT` raised to cover both.
    The entries already set stay in the environment `git()` builds, so they keep
    applying."""
    env = os.environ if env is None else env
    try:
        first = max(0, int(env.get("GIT_CONFIG_COUNT") or 0))
    except ValueError:
        first = 0
    out = {"GIT_INDEX_FILE": os.fspath(index),
           "GIT_CONFIG_COUNT": str(first + len(OWN_INDEX_CONFIG))}
    for n, (key, value) in enumerate(OWN_INDEX_CONFIG, start=first):
        out[f"GIT_CONFIG_KEY_{n}"] = key
        out[f"GIT_CONFIG_VALUE_{n}"] = value
    return out


def git(root: str | os.PathLike, *args: str, timeout_s: float = DEFAULT_TIMEOUT,
        stdin_data: bytes | str | None = None, author: tuple[str, str] | None = None,
        clean_env: bool = True, binary: bool = False,
        extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    """Run `git -C <root> <args>`; return the finished process.

    `stdout` and `stderr` are text (UTF-8, with bytes that aren't kept as surrogates);
    with `binary`, `stdout` is the bytes git wrote. `stdin_data` is fed on stdin, else stdin is
    closed. The exit status is not checked; git missing raises `OSError`, and a run past
    `timeout_s` seconds is killed and raises `subprocess.TimeoutExpired`. `author` (name,
    email) is set as author and committer. `extra_env` adds variables to git's
    environment.
    """
    from moxi import git as core

    return core.run(Path(root), *args, timeout_s=timeout_s, stdin_data=stdin_data,
                    extra_env=_added(author, extra_env, batch_ssh=True),
                    clean_env=clean_env, keep_config=False).completed(binary=binary)


def literal_pathspec(path: str | os.PathLike) -> str:
    """`path` as a literal pathspec: `[`, `*`, `?` and a leading `:` are plain characters."""
    return ":(literal)" + os.fspath(path)


def paths_problem(paths) -> str | None:
    """Why a list of paths can't go to git in argv, or None when it can: over
    `MAX_PATHS` paths or `MAX_PATH_BYTES` bytes of path text."""
    paths = list(paths)
    if len(paths) > MAX_PATHS:
        return f"{len(paths)} paths, more than the {MAX_PATHS} a list in argv may hold"
    size = sum(len(os.fsencode(p)) for p in paths)
    if size > MAX_PATH_BYTES:
        return (f"{size} bytes of path text, more than the {MAX_PATH_BYTES} a list in argv "
                "may hold")
    return None


class GitFailed(Exception):
    """A git call `changes()` made failed; the message holds git's own line."""

    def __init__(self, args, returncode: int, stderr: str):
        line = (stderr or "").strip().splitlines()
        super().__init__(f"git {' '.join(args)} exited {returncode}"
                         + (f": {line[-1]}" if line else ""))
        self.returncode = returncode
        self.stderr = stderr


def _zero(blob: str) -> bool:
    """True for the all-zero id git gives the side of a change that isn't there."""
    return not blob.strip("0")


@dataclass(frozen=True)
class Change:
    """One changed path. `status` is git's letter (`A`, `M`, `D`, `R`, `T`, ...);
    `old_path` is a rename's old side, else None; `blob` is the new side's object id,
    None for a deletion. `path` holds git's bytes exactly (`os.fsencode(path)` gives
    them back)."""

    status: str
    path: str
    old_path: str | None = None
    blob: str | None = None


def parse_raw(data: bytes) -> list[Change]:
    """`git diff-index`/`diff-tree --raw -z` output as `Change`s."""
    fields = data.split(b"\0")
    out: list[Change] = []
    i = 0
    while i < len(fields):
        meta = fields[i]
        if not meta.startswith(b":"):
            i += 1
            continue
        parts = meta[1:].decode("ascii", "replace").split()
        status, blob = parts[4][:1], parts[3]
        if status in ("R", "C"):
            old, new = os.fsdecode(fields[i + 1]), os.fsdecode(fields[i + 2])
            i += 3
        else:
            old, new = None, os.fsdecode(fields[i + 1])
            i += 2
        out.append(Change(status, new, old, None if _zero(blob) else blob))
    return out


def empty_tree(root: str | os.PathLike, *, timeout: float = DEFAULT_TIMEOUT) -> str:
    """The id of the empty tree in this repo's hash."""
    done = git(root, "hash-object", "-t", "tree", "--stdin", stdin_data=b"", timeout_s=timeout)
    if done.returncode != 0:
        raise GitFailed(("hash-object",), done.returncode, done.stderr)
    return done.stdout.strip()


def head_commit(root: str | os.PathLike, *, timeout: float = DEFAULT_TIMEOUT) -> str | None:
    """`HEAD`'s commit id, or None on an unborn branch."""
    done = git(root, "rev-parse", "-q", "--verify", "HEAD^{commit}", timeout_s=timeout)
    return done.stdout.strip() if done.returncode == 0 and done.stdout.strip() else None


def changes(root: str | os.PathLike, *, staged: bool = True,
            rev_range: tuple[str, str] | None = None, paths=(), renames: bool = True,
            timeout_s: float = DEFAULT_TIMEOUT, index: str | os.PathLike | None = None,
            base: str | None = None) -> list[Change]:
    """What changed under `paths` (every path when none): what is staged against `base`
    (default `HEAD`, or the empty tree on an unborn branch), or with `rev_range=(a, b)`
    between two commits. `index` names an index file to read in place of the work tree's
    own; git reads it with `own_index_env(index)`.

    Each path goes to git in its literal form, in argv: `paths` over `MAX_PATHS` paths or
    `MAX_PATH_BYTES` bytes raises `ValueError`. Renames are found (`-M`) unless
    `renames` is False. A git failure raises `GitFailed`.

    The one git call: `git diff-index --cached --raw -z [-M | --no-renames] <base> --
    <paths>`, or `git diff-tree -r --raw -z [-M | --no-renames] <a> <b> -- <paths>`.
    """
    paths = [os.fspath(p) for p in paths]
    problem = paths_problem(paths)
    if problem:
        raise ValueError(f"changes() takes at most {MAX_PATHS} paths and {MAX_PATH_BYTES} "
                         f"bytes in all; this list has {problem.split(',')[0]}")
    find = "-M" if renames else "--no-renames"
    tail = ["--", *(literal_pathspec(p) for p in paths)]
    if rev_range is not None:
        a, b = rev_range
        args = ["diff-tree", "-r", "--raw", "-z", find, a, b, *tail]
    else:
        if not staged:
            raise ValueError("changes() reads what is staged, or a rev_range=(a, b)")
        if base is None:
            base = head_commit(root, timeout=timeout_s) or empty_tree(root, timeout=timeout_s)
        args = ["diff-index", "--cached", "--raw", "-z", find, base, *tail]
    extra = None if index is None else own_index_env(index)
    done = git(root, *args, binary=True, timeout_s=timeout_s, extra_env=extra)
    if done.returncode != 0:
        raise GitFailed(args[:1], done.returncode, done.stderr)
    return parse_raw(done.stdout)


def zero_id(root: str | os.PathLike, *, timeout_s: float = DEFAULT_TIMEOUT) -> str:
    """The all-zero object id in this repo's hash: the old value that says a ref must not
    exist yet."""
    done = git(root, "rev-parse", "--show-object-format", timeout_s=timeout_s)
    return "0" * (64 if done.stdout.strip() == "sha256" else 40)


class RefTransaction:
    """One `git update-ref --stdin` transaction in the repo at `root`, driven a line at a
    time, so the caller acts between `prepare` and `commit` while git holds the refs'
    locks.

    `start()` (or entering it as a context manager) starts git and sends `start`.
    `update(ref, new, old)` and `verify(ref, old)` queue a change; `no_deref=True` sends
    `option no-deref` before it. `prepare()` locks every ref the transaction names and
    checks its old value: True on `prepare: ok`, False when git refused, with git's last
    line in `error`. Then `commit()` (True on `commit: ok`) or `abort()`. `close()`, which
    leaving the block calls, sends `abort` to a transaction not yet ended and closes
    git's stdin; git aborts a transaction whose stdin ends, so one whose process dies
    before `commit` changes nothing.

    `message` is the reflog message (`-m`); `config` pairs go to git as `-c key=value`;
    `extra_env` adds variables to git's environment, as `git()`'s does. Each answer is
    awaited up to `timeout_s` seconds; past it git is killed, the transaction is
    aborted, and `subprocess.TimeoutExpired` is raised. git missing raises `OSError`.
    """

    def __init__(self, root: str | os.PathLike, *, message: str | None = None,
                 config: tuple[tuple[str, str], ...] = (),
                 timeout_s: float = DEFAULT_TIMEOUT,
                 extra_env: dict[str, str] | None = None):
        self.root = Path(root)
        self.message = message
        self.config = tuple(config)
        self.timeout_s = timeout_s
        self.extra_env = extra_env
        #: git's last line when a step was refused, else None.
        self.error: str | None = None
        #: "new", "open", "prepared", "committed", "aborted" or "failed".
        self.state = "new"
        self._program = "git"
        self._proc: subprocess.Popen | None = None
        self._lines: queue.Queue = queue.Queue()
        self._err: list[bytes] = []
        self._threads: list[threading.Thread] = []

    def __enter__(self) -> RefTransaction:
        self.start()
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    @property
    def argv(self) -> list[str]:
        out = [self._program, "-C", os.fspath(self.root)]
        for key, value in self.config:
            out += ["-c", f"{key}={value}"]
        out.append("update-ref")
        if self.message is not None:
            out += ["-m", self.message]
        return [*out, "--stdin"]

    def start(self) -> bool:
        if self.state != "new":
            raise RuntimeError(f"the transaction is {self.state}, not new")
        from moxi import git as core

        env = git_env(extra=self.extra_env, batch_ssh=False)
        program = core.find(env)
        if program is None:
            raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), "git")
        self._program = program
        self._proc = subprocess.Popen(
            self.argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env=env)
        for stream, take, mark_end in ((self._proc.stdout, self._lines.put, True),
                                       (self._proc.stderr, self._err.append, False)):
            thread = threading.Thread(target=_pump, args=(stream, take),
                                      kwargs={"mark_end": mark_end}, daemon=True)
            thread.start()
            self._threads.append(thread)
        self.state = "open"
        return self._ask("start", "start: ok", next_state="open")

    def update(self, ref: str, new: str, old: str, *, no_deref: bool = False) -> None:
        self._queue(f"update {ref} {new} {old}", no_deref=no_deref)

    def verify(self, ref: str, old: str, *, no_deref: bool = False) -> None:
        self._queue(f"verify {ref} {old}", no_deref=no_deref)

    def prepare(self) -> bool:
        return self._ask("prepare", "prepare: ok", next_state="prepared")

    def commit(self) -> bool:
        return self._ask("commit", "commit: ok", next_state="committed")

    def abort(self) -> bool:
        if self.state not in ("open", "prepared"):
            return False
        return self._ask("abort", "abort: ok", next_state="aborted")

    def close(self) -> None:
        """End the transaction (abort unless it committed) and wait for git to exit."""
        proc = self._proc
        if proc is None:
            return
        if self.state in ("open", "prepared"):
            try:
                self.abort()
            except subprocess.TimeoutExpired:
                pass
        with contextlib.suppress(OSError):
            proc.stdin.close()
        try:
            proc.wait(timeout=self.timeout_s)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        for thread in self._threads:
            thread.join(timeout=1)
        if self.state not in ("committed", "aborted", "failed"):
            self.state = "aborted"

    def _queue(self, line: str, *, no_deref: bool) -> None:
        if self.state != "open":
            raise RuntimeError(f"the transaction is {self.state}, not open")
        if no_deref:
            self._send("option no-deref")
        self._send(line)

    def _send(self, line: str) -> bool:
        try:
            self._proc.stdin.write(line.encode("utf-8") + b"\n")
            self._proc.stdin.flush()
        except OSError:
            return False
        return True

    def _ask(self, command: str, want: str, *, next_state: str) -> bool:
        if self.state not in ("open", "prepared"):
            raise RuntimeError(f"the transaction is {self.state}; it can't {command}")
        deadline = time.monotonic() + self.timeout_s
        sent = self._send(command)
        while sent:
            try:
                line = self._lines.get(timeout=max(0.0, deadline - time.monotonic()))
            except queue.Empty:
                self._proc.kill()
                self.state = "failed"
                raise subprocess.TimeoutExpired(self.argv, self.timeout_s) from None
            if line is None:
                break
            if line.decode("utf-8", "replace").rstrip("\r\n") == want:
                self.state = next_state
                return True
        self._fail(command)
        return False

    def _fail(self, command: str) -> None:
        with contextlib.suppress(subprocess.TimeoutExpired):
            self._proc.wait(timeout=self.timeout_s)
        for thread in self._threads:
            thread.join(timeout=1)
        text = b"".join(self._err).decode("utf-8", "replace").strip().splitlines()
        self.error = text[-1] if text else f"git update-ref --stdin ended at {command}"
        self.state = "failed"


def _pump(stream, take, *, mark_end: bool) -> None:
    """Hand each line `stream` gives to `take`; with `mark_end`, then None at its end."""
    try:
        for line in iter(stream.readline, b""):
            take(line)
    except (OSError, ValueError):
        pass
    if mark_end:
        take(None)


__all__ = [
    "Change",
    "GitFailed",
    "MAX_PATHS",
    "MAX_PATH_BYTES",
    "OWN_INDEX_CONFIG",
    "RefTransaction",
    "changes",
    "empty_tree",
    "git",
    "git_env",
    "head_commit",
    "literal_pathspec",
    "local_env_vars",
    "own_index_env",
    "parse_raw",
    "paths_problem",
    "zero_id",
]
