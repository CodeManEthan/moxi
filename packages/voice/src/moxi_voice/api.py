"""What voice offers other modules (interface 1).

`file_instructions(path)` is one line that says how to turn that sound file into text,
for a module that has just written one, such as a recording, to print.
"""

from __future__ import annotations

import os

from moxi import terminal


def file_instructions(path: str | os.PathLike) -> str:
    """One line naming the command that prints the words spoken in the file at `path`."""
    line = terminal.pasted_line(["moxi", "voice", "hear", os.fspath(path)])
    return f"To turn it into text on this computer: {line}"
