"""Hook commands formed for the shell that runs them."""

from __future__ import annotations

import shlex
import subprocess
from collections.abc import Sequence


def form_command(words: Sequence[str], *, shell: str = "posix"):
    """One hook command for `shell`: argv where the harness takes argv, else one
    string quoted for that shell."""
    argv = [str(w) for w in words]
    if shell == "argv":
        return argv
    if shell == "posix":
        return shlex.join(argv)
    if shell == "cmd":
        return subprocess.list2cmdline(argv)
    if shell == "powershell":
        return "& " + " ".join("'" + w.replace("'", "''") + "'" for w in argv) \
            + "; exit $LASTEXITCODE"
    raise ValueError(f"unknown hook shell {shell!r}")


__all__ = ["form_command"]
