"""git, run for cloud: every call through the core's `moxi.git.run` with a timeout, never
asking for a password at a terminal and never taking a lock git can do without. A window
or a helper may still ask, for a passphrase or a new host's key.

`run(args, cwd=...)` returns a `Ran`: git's exit code, its output and its error text as
lines, or, when git couldn't be run or ran past its time, `code` None and `why` saying
which. Nothing here raises for git's own answer.

`ask_top`, `ask_prefix`, `ask_origin` and `ask_remotes` return a `Told`, which tells what
isn't there from what git couldn't say. `top`, `origin` and `remotes` give its value alone.
"""

from __future__ import annotations

import errno
import os
import stat
from dataclasses import dataclass, field
from typing import Any

from moxi import git as core_git

#: How long one git call may take that reads only this machine, in seconds.
LOCAL_TIMEOUT_S = 15.0
#: How long one git call may take that reaches a remote, in seconds.
REMOTE_TIMEOUT_S = 60.0


@dataclass(frozen=True)
class Ran:
    """One git call: its exit `code` (None when it couldn't run or timed out, with `why`),
    its standard output `out` and its error text `err`, each decoded and stripped, for
    showing and storing. `answer` is the core's answer behind it, whose `text` and `line`
    give a path that will be opened; None when `cwd` can't be entered."""

    code: int | None
    out: str = ""
    err: str = ""
    why: str = ""
    answer: core_git.Answer | None = field(default=None, repr=False, compare=False)

    @property
    def ok(self) -> bool:
        return self.code == 0

    @property
    def answered(self) -> bool:
        """Whether git ran to its end, whatever it said."""
        return self.answer is not None and self.answer.answered

    def line(self) -> str:
        """git's own last line of error text, else why it didn't run, else its code."""
        for text in (self.err, self.why):
            lines = [line.strip() for line in text.splitlines() if line.strip()]
            if lines:
                return lines[-1]
        return f"git exited {self.code}"

    def words(self) -> str:
        """All of git's error text on one line, else what `line` gives. No single line of
        git's holds the reason in every case."""
        return " ".join(self.err.split()) or self.line()


@dataclass(frozen=True)
class Told:
    """What git told about a folder: the `value`; or None with `unread` empty, when there
    is none; or None with `unread` saying why that isn't known. `answered` is False when
    git gave no answer at all."""

    value: Any
    unread: str = ""
    answered: bool = True


def present() -> bool:
    """True when `run` finds a git on PATH."""
    return core_git.find() is not None


def run(args: list[str], *, cwd: str | os.PathLike | None = None,
        timeout_s: float = LOCAL_TIMEOUT_S, tell_no_repo: bool = False,
        stdin_data: bytes | None = None) -> Ran:
    """Run `git <args>` in `cwd` (see the module's docs), with `stdin_data` as its input.
    `tell_no_repo` is the core's."""
    if cwd is not None:
        try:
            _enter(cwd)
        except OSError as exc:
            return _not_run(exc)
    # `git status` otherwise locks the index to save what it refreshed: that gets in the
    # way of a git someone else runs, and a killed one leaves the lock behind.
    extra_env = {"GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0"}
    answer = core_git.run(cwd, *args, timeout_s=timeout_s, extra_env=extra_env, asks=True,
                          tell_no_repo=tell_no_repo, stdin_data=stdin_data)
    if answer.state == core_git.TIMED_OUT:
        return Ran(None, why=f"git {args[0]} took longer than {timeout_s:g} s",
                   answer=answer)
    if answer.state == core_git.NOT_RUN:
        return _not_run(answer.error, answer)
    return Ran(answer.code, answer.shown.strip(),
               answer.err.decode("utf-8", "replace").strip(), answer=answer)


@dataclass(frozen=True)
class RanBytes:
    """One git call like `Ran`, its standard output `out` the bytes git wrote."""

    code: int | None
    out: bytes = b""
    err: str = ""
    why: str = ""

    @property
    def ok(self) -> bool:
        return self.code == 0

    def line(self) -> str:
        return Ran(self.code, "", self.err, self.why).line()


def run_bytes(args: list[str], *, cwd: str | os.PathLike | None = None,
              stdin_data: bytes | None = None,
              timeout_s: float = LOCAL_TIMEOUT_S) -> RanBytes:
    """Run `git <args>` in `cwd` as `run` does, with `stdin_data` as its input."""
    ran = run(args, cwd=cwd, timeout_s=timeout_s, stdin_data=stdin_data)
    return RanBytes(ran.code, ran.answer.out if ran.answer else b"", ran.err, ran.why)


def _enter(cwd: str | os.PathLike) -> None:
    """Raise the `OSError` of a folder no program can be started in. git would exit 128
    for one, as for a fault it finds in a repository, and take an empty name for this
    process's own folder."""
    if not stat.S_ISDIR(os.stat(cwd).st_mode):
        raise NotADirectoryError(errno.ENOTDIR, os.strerror(errno.ENOTDIR))
    if not os.access(cwd, os.X_OK):
        raise PermissionError(errno.EACCES, os.strerror(errno.EACCES))


def _not_run(exc: OSError | None, answer: core_git.Answer | None = None) -> Ran:
    return Ran(None, why=f"git can't be run ({getattr(exc, 'strerror', None) or exc})",
               answer=answer)


def ask_origin(work_dir: str | os.PathLike) -> Told:
    """The `origin` remote's URL as `work_dir`'s config writes it (no `insteadOf`
    rewrite)."""
    return _config(run(["config", "--get", "remote.origin.url"], cwd=work_dir))


def ask_remotes(work_dir: str | os.PathLike) -> Told:
    """Each remote of `work_dir` as `(name, url)`, the URL as its config writes it; None
    when it has none."""
    told = _config(run(["config", "--get-regexp", r"^remote\..*\.url$"], cwd=work_dir))
    out = []
    for line in (told.value or "").splitlines():
        key, _, url = line.partition(" ")
        name = key[len("remote."):-len(".url")]
        if name and url:
            out.append((name, url.strip()))
    return Told(out or None, told.unread, told.answered)


def _config(ran: Ran) -> Told:
    """What a `git config` read told: it exits 1 when nothing is set."""
    if ran.ok or ran.code == 1:
        return Told((ran.out or None) if ran.ok else None)
    return Told(None, ran.words(), ran.answered)


def ask_top(path: str | os.PathLike) -> Told:
    """The top of the git work tree `path` is in, a path to open."""
    ran, told = _ask_tree(path, "--show-toplevel")
    line = ran.answer.line if ran.ok else ""
    return Told(os.path.normpath(line)) if line else told


def ask_prefix(path: str | os.PathLike) -> Told:
    """`path` inside its git work tree, `/`-separated and empty at the top."""
    ran, told = _ask_tree(path, "--show-prefix")
    return Told(ran.out.strip("/")) if ran.ok else told


def _ask_tree(path: str | os.PathLike, option: str) -> tuple[Ran, Told]:
    """`git rev-parse <option>` in `path`, and what it told when it has no value."""
    ran = run(["rev-parse", option], cwd=path, tell_no_repo=True)
    if ran.ok or (ran.answer is not None and ran.answer.state == core_git.NO_REPO):
        return ran, Told(None)
    return ran, Told(None, ran.words(), ran.answered)


def origin(work_dir: str | os.PathLike) -> str | None:
    """`ask_origin`'s URL, or None when there is none or git can't say."""
    return ask_origin(work_dir).value


def remotes(work_dir: str | os.PathLike) -> list[tuple[str, str]]:
    """`ask_remotes`' rows, none when git can't say."""
    return ask_remotes(work_dir).value or []


def top(path: str | os.PathLike) -> str | None:
    """`ask_top`'s path, or None when there is none or git can't say."""
    return ask_top(path).value


__all__ = [
    "LOCAL_TIMEOUT_S",
    "REMOTE_TIMEOUT_S",
    "Ran",
    "RanBytes",
    "Told",
    "ask_origin",
    "ask_prefix",
    "ask_remotes",
    "ask_top",
    "origin",
    "present",
    "remotes",
    "run",
    "run_bytes",
    "top",
]
