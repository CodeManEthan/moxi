"""Hook commands formed for the shell that runs them."""

from __future__ import annotations

import shlex
import subprocess
from collections.abc import Sequence


#: What a word of an unquoted `cmd.exe` command may hold beside letters and digits.
_BARE = frozenset("-_.:\\/=~ ")


def _bare(word: str) -> str:
    """`word` for `cmd.exe` with no quotes, its spaces escaped: a harness that quotes the
    whole command again breaks any quote inside it."""
    if not word or not all(c.isalnum() or c in _BARE for c in word):
        raise ValueError(f"{word!r} can't be written in a cmd.exe command with no quotes")
    return word.replace(" ", "^ ")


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
    if shell == "cmd-bare":
        return " ".join(map(_bare, argv))
    if shell == "powershell":
        return "& " + " ".join("'" + w.replace("'", "''") + "'" for w in argv) \
            + "; exit $LASTEXITCODE"
    raise ValueError(f"unknown hook shell {shell!r}")


__all__ = ["form_command"]
