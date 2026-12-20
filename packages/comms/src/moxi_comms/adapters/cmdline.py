"""The rule for a harness that is a Windows batch file.

On Windows a `.cmd` or `.bat` program (npm's `claude.cmd`) runs through `cmd.exe`, whose
parsing is not the quoting `subprocess.list2cmdline` writes: `%` expands a variable, `&`
and `|` start another command, `^` escapes, and a quote changes what the rest means. So
comms starts such a harness only with arguments `cmd.exe` reads as written, and refuses a
launch with any other before anything starts. An `.exe` harness, and every harness on
Linux and macOS, takes any argument.
"""
from __future__ import annotations

import ntpath
import os
from collections.abc import Iterable

#: The characters `cmd.exe` reads otherwise, with how a refusal names each.
SPECIAL = {
    '"': "a double quote",
    "%": "a percent sign",
    "!": "an exclamation mark",
    "^": "a caret",
    "&": "an ampersand",
    "|": "a vertical bar",
    "<": "a less-than sign",
    ">": "a greater-than sign",
    "\r": "a carriage return",
    "\n": "a newline",
}

#: The suffixes `cmd.exe` runs.
BATCH = (".bat", ".cmd")


def batch_refusal(program: str, words: Iterable[tuple[int, str]], *,
                  system: str = os.name) -> str | None:
    """Why `program` can't be started with `words`, or None.

    `words` are (position in the argv, word) pairs: the ones a user gave. The program is
    a batch file only on Windows, by its suffix."""
    if system != "nt" or not program.lower().endswith(BATCH):
        return None
    name = ntpath.basename(program)
    for position, word in words:
        for char, said in SPECIAL.items():
            if char in word:
                return (f"{name} runs through cmd.exe, which would read argument "
                        f"{position} ({said}) differently from how it is written; "
                        "pass it without that character, or run a program that isn't "
                        "a .cmd or .bat")
    return None
