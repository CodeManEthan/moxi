"""One-off jobs in the user's desktop session, on launchd: `start_in_session` and
`has_session`.

A process started from an ssh session on macOS can't open the login keychain; one started
as a launchd job in the user's `gui/<uid>` domain can. `start_in_session(name, argv, *,
env, cwd, output)` starts `argv` once as such a job: its plist, labelled
`moxi.session.<name>` (`moxi.<tag>.session.<name>` for a tagged home), is written 0600
under the core's state folder (`STATE/moxi/session-jobs`) with ProgramArguments `argv`,
EnvironmentVariables `env`, WorkingDirectory `cwd`, StandardOutPath and
StandardErrorPath `output`, RunAtLoad, no KeepAlive, and AbandonProcessGroup, so what the
job starts outlives it; then it is bootstrapped into `gui/<uid>`, which runs it at once.
Before that, each job of the folder whose run has ended (its label not loaded, or loaded
with no pid, and its plist written at least `START_GRACE_S` ago, so a job another start
has just bootstrapped and launchd hasn't spawned yet is left alone) is booted out and its
plist removed, and a job already loaded under the same label is booted out. `has_session()` says whether the user's desktop session
exists: `launchctl print gui/<uid>` answers.

Both go through the fence's launchd verbs (`bootstrap`, `bootout`, `print`) and run only
on the launchd backend: elsewhere `has_session` is False and `start_in_session` raises
`SessionUnavailable`. A start the supervisor refuses raises `SessionStartFailed` with its
words. Both errors are `OSError`s, as a process that can't be started is.
"""

from __future__ import annotations

import re
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

#: The folder under the core's state folder that holds the job plists.
JOBS = "session-jobs"
#: The label part every desktop-session job carries.
SESSION = "session"
#: A job's name: letters, digits, `.`, `_` and `-`, as a launchd label part.
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_HEAD = "<!-- moxi session job -->"
#: How long after its plist is written a job with no pid is taken as not yet spawned,
#: rather than ended, in seconds.
START_GRACE_S = 120.0


class SessionUnavailable(OSError):
    """No desktop session job runs here: the supervisor is not launchd."""


class SessionStartFailed(OSError):
    """The supervisor refused the job: its words."""


@dataclass(frozen=True)
class SessionJob:
    """A job `start_in_session` started: its `label` and its `plist`."""

    label: str
    plist: Path


def _impl():
    from . import _backend

    try:
        impl = _backend.implementation()
    except NotImplementedError:
        return None
    return impl if impl is not None and impl.name == "launchd" else None


def label(name: str) -> str:
    """The job label for `name`, with this home's tag."""
    from ._home import home_tag

    if not isinstance(name, str) or not _NAME.fullmatch(name):
        raise ValueError(f"{name!r} is not a job name: letters, digits, '.', '_' and '-'")
    tag = home_tag()
    return f"moxi.{SESSION}.{name}" if tag is None else f"moxi.{tag}.{SESSION}.{name}"


def jobs_dir() -> Path:
    """The folder the job plists are written in."""
    from .. import paths

    return paths.core().state_dir() / JOBS


def has_session(*, runner=None) -> bool:
    """Whether the user's desktop session (`gui/<uid>`) exists here; False off launchd."""
    from ._apply import fence

    impl = _impl()
    if impl is None:
        return False
    return fence(impl, runner).run("print", impl.domain).ok


def start_in_session(name: str, argv: Sequence[str], *, env: Mapping[str, str],
                     cwd: str, output: str, runner=None) -> SessionJob:
    """Start `argv` once as a job in the user's desktop session (see the module's text).
    Raises `SessionUnavailable` off launchd, `SessionStartFailed` when the supervisor
    refuses it, and `ValueError` for a name, word or value a plist can't carry."""
    from .. import files
    from ._apply import fence as fence_of
    from ._launchd import _document

    impl = _impl()
    if impl is None:
        raise SessionUnavailable("a desktop session job runs only under launchd")
    job = label(name)
    fence = fence_of(impl, runner)
    job_dir = jobs_dir()
    job_dir.mkdir(parents=True, exist_ok=True)
    _sweep(impl, fence, job_dir, also=job)
    body = {"Label": job, "ProgramArguments": [str(a) for a in argv],
            "EnvironmentVariables": {str(k): str(v) for k, v in env.items()},
            "WorkingDirectory": str(cwd), "StandardOutPath": str(output),
            "StandardErrorPath": str(output), "RunAtLoad": True,
            "AbandonProcessGroup": True}
    plist = job_dir / f"{job}.plist"
    files.atomic_write(plist, _document([_HEAD], body), mode=0o600)
    ran = fence.run("bootstrap", impl.domain, str(plist))
    if not ran.ok:
        plist.unlink(missing_ok=True)
        raise SessionStartFailed(ran.failure())
    return SessionJob(job, plist)


def _sweep(impl, fence, job_dir: Path, *, also: str) -> None:
    """Boot out each job of `job_dir` whose run has ended, and the one labelled `also`,
    and remove their plists. A job with no pid whose plist is younger than
    `START_GRACE_S` is left: launchd may not have spawned it yet."""
    read = impl._services(fence)
    services = read if isinstance(read, dict) else {}
    for plist in sorted(job_dir.glob("*.plist")):
        job = plist.name[:-len(".plist")]
        pid = services.get(job, (None, None))[0]
        if job != also and (pid is not None or _younger_than(plist, START_GRACE_S)):
            continue
        if job in services:
            fence.run("bootout", impl.target(job))
        plist.unlink(missing_ok=True)


def _younger_than(plist: Path, seconds: float) -> bool:
    try:
        written = plist.stat().st_mtime
    except OSError:
        return False
    return time.time() - written < seconds


__all__ = ["JOBS", "START_GRACE_S", "SessionJob", "SessionStartFailed", "SessionUnavailable",
           "has_session", "jobs_dir", "label", "start_in_session"]
