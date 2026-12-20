"""Run one POSIX ssh and give its ProxyCommand a bounded end after ssh exits."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from collections.abc import Sequence

_HUP_IGNORED = ("/bin/sh", "-c", 'trap "" HUP; exec "$@"', "ssh")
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


def run(argv: Sequence[str], *, grace_s: float) -> int:
    """Run ssh in its own session and return its exit code once that session is empty."""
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
    child = subprocess.Popen([*_HUP_IGNORED, *argv], start_new_session=True)
    returncode = child.wait()
    if not _group_ends(child.pid, grace_s):
        _signal_group(child.pid, signal.SIGTERM)
        kill_grace_s = min(1.0, max(0.1, grace_s))
        if not _group_ends(child.pid, kill_grace_s):
            _signal_group(child.pid, signal.SIGKILL)
            _group_ends(child.pid, kill_grace_s)
    return 128 - returncode if returncode < 0 else returncode


def main(argv: Sequence[str] | None = None) -> int:
    """Run the grace and ssh words passed by `ssh_argv`."""
    words = list(sys.argv[1:] if argv is None else argv)
    if len(words) < 2:
        raise SystemExit("usage: python -m moxi_machines._ssh_session GRACE_S SSH ...")
    return run(words[1:], grace_s=float(words[0]))


if __name__ == "__main__":
    raise SystemExit(main())
