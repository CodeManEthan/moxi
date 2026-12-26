"""Run one POSIX ssh and give its ProxyCommand a bounded end after ssh exits.

The supervisor (`run`) stays in its caller's process group; ssh and the jump it starts sit
in a session of their own. A signal the supervisor can catch it passes on. For one it
can't (SIGKILL, to it alone or to its whole group) it keeps a guard: this module again, in
a session of its own, holding `moxi.proc`'s lifeline on the supervisor. When the
supervisor is gone the guard ends ssh as the supervisor would, ssh alone first, so the
jump still carries its goodbye, then whatever is left.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Sequence

from moxi import proc

_HUP_IGNORED = ("/bin/sh", "-c", 'trap "" HUP; exec "$@"', "ssh")
_GUARD = "--guard"
_POLL_S = 0.05


def _group_alive(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _signal_group(pgid: int, signum: int) -> None:
    try:
        os.killpg(pgid, signum)
    except (ProcessLookupError, PermissionError):
        pass


def _group_ends(pgid: int, wait_s: float) -> bool:
    deadline = time.monotonic() + wait_s
    while _group_alive(pgid):
        if time.monotonic() >= deadline:
            return False
        time.sleep(_POLL_S)
    return True


def _end_group(pgid: int, grace_s: float) -> None:
    """Give ssh's group `grace_s` to end by itself, then SIGTERM, then SIGKILL."""
    if _group_ends(pgid, grace_s):
        return
    _signal_group(pgid, signal.SIGTERM)
    kill_grace_s = min(1.0, max(0.1, grace_s))
    if not _group_ends(pgid, kill_grace_s):
        _signal_group(pgid, signal.SIGKILL)
        _group_ends(pgid, kill_grace_s)


def _start_guard(grace_s: float) -> tuple[subprocess.Popen, int, int]:
    """Start the guard, in a session of its own from its first instruction, so no signal
    to this process's group reaches it. Returns it, the lifeline's write end, which this
    process holds open for as long as it lives, and the pipe ssh's pid is written to."""
    held, lifeline = os.pipe()
    told, tell = os.pipe()
    try:
        guard = subprocess.Popen(
            [sys.executable, "-P", "-m", "moxi_machines._ssh_session", _GUARD, str(grace_s),
             str(told)],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            env=proc.exec_env(held), pass_fds=(held, told), start_new_session=True)
    finally:
        os.close(held)
        os.close(told)
    return guard, lifeline, tell


def _guard(told: int, grace_s: float) -> int:
    """Wait for the supervisor to go, then end the ssh whose pid `told` gives, if one was
    started."""
    gone = threading.Event()
    proc.lifeline(gone.set)
    gone.wait()
    # The end of the pipe comes once the supervisor is gone and any ssh it was starting
    # has written its pid, so an empty read means there is no ssh.
    with open(told, "rb") as fh:
        said = fh.read()
    if not said:
        return 0
    pid = int(said)
    try:
        os.kill(pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        pass
    _end_group(pid, grace_s)
    return 0


def run(argv: Sequence[str], *, grace_s: float) -> int:
    """Run ssh in its own session and return its exit code once that session is empty."""
    # Before the handlers: an interrupt here ends this process, and the guard with it.
    guard, _lifeline, tell = _start_guard(grace_s)
    child: subprocess.Popen | None = None
    forwarded = 0

    def forward(signum, _frame) -> None:
        nonlocal forwarded
        if child is None or child.returncode is not None:
            return
        forwarded += 1
        try:
            if forwarded == 1:
                os.kill(child.pid, signum)
            else:
                os.killpg(child.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass

    signal.signal(signal.SIGINT, forward)
    signal.signal(signal.SIGTERM, forward)
    # The child writes its own pid before it becomes ssh, so there is no moment when ssh
    # runs and the guard can't learn of it.
    child = subprocess.Popen([*_HUP_IGNORED, *argv], start_new_session=True,
                             preexec_fn=lambda: os.write(tell, str(os.getpid()).encode()))
    os.close(tell)
    returncode = child.wait()
    _end_group(child.pid, grace_s)
    guard.kill()
    guard.wait()
    return 128 - returncode if returncode < 0 else returncode


def main(argv: Sequence[str] | None = None) -> int:
    """Run the grace and ssh words passed by `ssh_argv`, or the guard `run` starts."""
    words = list(sys.argv[1:] if argv is None else argv)
    if len(words) == 3 and words[0] == _GUARD:
        return _guard(int(words[2]), float(words[1]))
    if len(words) < 2:
        raise SystemExit("usage: python -m moxi_machines._ssh_session GRACE_S SSH ...")
    return run(words[1:], grace_s=float(words[0]))


if __name__ == "__main__":
    raise SystemExit(main())
