"""git, run for cloud: every call through `moxi.proc.run` with a timeout, never asking for
a password at a terminal and never taking a lock git can do without.

`run(args, cwd=...)` returns a `Ran`: git's exit code, its output and its error text as
lines, or, when git couldn't be run or ran past its time, `code` None and `why` saying
which. Nothing here raises for git's own answer.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass

#: How long one git call may take that reads only this machine, in seconds.
LOCAL_TIMEOUT_S = 15.0
#: How long one git call may take that reaches a remote, in seconds.
REMOTE_TIMEOUT_S = 60.0


@dataclass(frozen=True)
class Ran:
    """One git call: its exit `code` (None when it couldn't run or timed out, with `why`),
    its standard output `out` and its error text `err`, each decoded and stripped."""

    code: int | None
    out: str = ""
    err: str = ""
    why: str = ""

    @property
    def ok(self) -> bool:
        return self.code == 0

    def line(self) -> str:
        """git's own last line of error text, else why it didn't run, else its code."""
        for text in (self.err, self.why):
            lines = [line.strip() for line in text.splitlines() if line.strip()]
            if lines:
                return lines[-1]
        return f"git exited {self.code}"


def present() -> bool:
    """True when `git` is on PATH."""
    return shutil.which("git") is not None


def run(args: list[str], *, cwd: str | os.PathLike | None = None,
        timeout_s: float = LOCAL_TIMEOUT_S) -> Ran:
    """Run `git <args>` in `cwd` (see the module's docs)."""
    done = run_bytes(args, cwd=cwd, timeout_s=timeout_s)
    return Ran(done.code, _text(done.out), done.err, done.why)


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
    from moxi import proc

    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    # `git status` otherwise locks the index to save what it refreshed: that gets in the
    # way of a git someone else runs, and a killed one leaves the lock behind.
    env["GIT_OPTIONAL_LOCKS"] = "0"
    try:
        done = proc.run(["git", *args], timeout_s=timeout_s, cwd=cwd, env=env,
                        stdin_data=stdin_data)
    except subprocess.TimeoutExpired:
        return RanBytes(None, why=f"git {args[0]} took longer than {timeout_s:g} s")
    except OSError as exc:
        return RanBytes(None, why=f"git can't be run ({exc.strerror or exc})")
    return RanBytes(done.returncode, done.stdout or b"", _text(done.stderr))


def _text(raw: bytes | None) -> str:
    return (raw or b"").decode("utf-8", "replace").strip()


def origin(work_dir: str | os.PathLike) -> str | None:
    """The `origin` remote's URL as `work_dir`'s config writes it (no `insteadOf`
    rewrite), or None when it has none or git can't say."""
    found = run(["config", "--get", "remote.origin.url"], cwd=work_dir)
    return (found.out or None) if found.ok else None


def remotes(work_dir: str | os.PathLike) -> list[tuple[str, str]]:
    """Each remote of `work_dir` as `(name, url)`, the URL as its config writes it."""
    found = run(["config", "--get-regexp", r"^remote\..*\.url$"], cwd=work_dir)
    out = []
    for line in found.out.splitlines() if found.ok else ():
        key, _, url = line.partition(" ")
        name = key[len("remote."):-len(".url")]
        if name and url:
            out.append((name, url.strip()))
    return out


def top(path: str | os.PathLike) -> str | None:
    """The top of the git work tree `path` is in, or None."""
    found = run(["rev-parse", "--show-toplevel"], cwd=path)
    return os.path.normpath(found.out) if found.ok and found.out else None


__all__ = ["LOCAL_TIMEOUT_S", "REMOTE_TIMEOUT_S", "Ran", "RanBytes", "origin", "present",
           "remotes", "run", "run_bytes", "top"]
