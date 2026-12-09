"""The block the setup script writes into Claude Code's `CLAUDE.md` in a cloud session's
VM, and its removal by `moxi cloud setup`.

The block sits between two marker lines of its own, `START` and `END`, which name moxi
cloud and differ from loadout's (`<!-- moxi loadout: ... -->`), so neither module takes
out the other's text. Claude Code reads the file as user instructions when the session
starts; the block tells the agent to run `moxi cloud setup`, attach each repo its
`attach:` lines name and run it again, then read each file its `read:` lines name.
"""

from __future__ import annotations

import os

START = "<!-- moxi cloud setup block: moxi cloud setup takes it out -->"
END = "<!-- moxi cloud setup block end -->"
#: The block's words, between its markers.
TEXT = ("Before the task, run `moxi cloud setup`. If it prints `attach:` lines, add each "
        "repository they name to this session, then run `moxi cloud setup` again. Then "
        "read each file its `read:` lines name and follow it.")
#: The file name under Claude Code's folder.
FILE = "CLAUDE.md"


def text() -> str:
    """The whole block, its markers included, ending in a newline."""
    return f"{START}\n{TEXT}\n{END}\n"


def without(content: str) -> tuple[str, bool]:
    """`content` with every block taken out, and whether one was there. A start marker
    with no end after it takes nothing out."""
    lines = content.splitlines(keepends=True)
    out: list[str] = []
    found = False
    i = 0
    while i < len(lines):
        if lines[i].strip() == START:
            end = next((j for j in range(i + 1, len(lines)) if lines[j].strip() == END),
                       None)
            if end is not None:
                found = True
                i = end + 1
                continue
        out.append(lines[i])
        i += 1
    return "".join(out), found


#: What `take_out` did.
TAKEN = "taken"
REMOVED = "removed"
ABSENT = "absent"


def take_out(path: str | os.PathLike) -> str:
    """Take the block out of the file at `path`: `TAKEN` when the file keeps other text,
    `REMOVED` when nothing else was in it and the file is gone, `ABSENT` when it held no
    block or isn't there. Raises `OSError` when the file can't be read or written."""
    try:
        with open(path, encoding="utf-8", newline="") as fh:
            content = fh.read()
    except FileNotFoundError:
        return ABSENT
    rest, found = without(content)
    if not found:
        return ABSENT
    if not rest.strip():
        os.remove(path)
        return REMOVED
    from moxi import files

    files.atomic_write(path, rest.encode("utf-8"), mode=os.stat(path).st_mode & 0o777)
    return TAKEN


__all__ = ["ABSENT", "END", "FILE", "REMOVED", "START", "TAKEN", "TEXT", "take_out", "text",
           "without"]
