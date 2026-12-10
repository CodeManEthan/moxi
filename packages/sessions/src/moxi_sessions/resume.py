"""The command each harness takes to pick a session up again.

A line is in the table only where the harness's own help text names the option or the
subcommand that takes a session id. A harness with no line answers None: nothing is made
up for it. Each line says whether its command must be run in the session's folder. Where
it must and the folder is not known, the answer is None too: a command is not handed out
without the place it works in.

* Claude Code: `claude --resume <id>`, run in the session's folder.
* Codex: `codex resume <id>`, run in any folder.
* OpenCode: `opencode --session <id>`, run in the session's folder.
* Pi: `pi --session <id>`, run in the session's folder.

The help texts name the option or the subcommand; none says where the command is run.
That part of each line rests on how the harness files its sessions: Claude Code keeps a
transcript under a folder named for the directory the session ran in, and a Codex rollout
is filed by its date and found by its thread id. OpenCode's line is taken to be like
Claude Code's. Pi files a session under a folder named for the directory it ran in, so
its line is taken to be like Claude Code's too. No session was resumed to check a line.
"""

from __future__ import annotations

import shlex
from dataclasses import dataclass
from typing import Any

from .shape import ANTIGRAVITY, CLAUDE, CODEX, GROK, MUSE, OPENCODE, PI


@dataclass(frozen=True)
class Line:
    """One harness's resume command: the words before the session id, and whether the
    command is run in the session's folder."""

    words: tuple[str, ...]
    in_work_dir: bool


#: The resume command of each harness that has one.
LINES: dict[str, Line | None] = {
    CLAUDE: Line(("claude", "--resume"), in_work_dir=True),
    CODEX: Line(("codex", "resume"), in_work_dir=False),
    OPENCODE: Line(("opencode", "--session"), in_work_dir=True),
    MUSE: None,
    GROK: Line(("grok", "--resume"), in_work_dir=True),
    ANTIGRAVITY: None,
    PI: Line(("pi", "--session"), in_work_dir=True),
}


def resume(harness: str, session: Any, work_dir: str | None = None) -> dict[str, Any] | None:
    """`{"command", "folder"}` for picking `session` up again in `harness`. None for a
    harness with no line in the table, for a session with no id, and for a harness whose
    command must be run in the session's folder when `folder` is not known.

    `command` is one shell line; the id is quoted where it holds a character a shell
    would read. `folder` is where to run it: the session's folder for a harness whose
    command is run there, and None for a harness whose command runs anywhere, so a None
    `folder` beside a command means the command needs no folder."""
    if harness not in LINES:
        raise ValueError(f"{harness!r} is not a harness sessions reads")
    line = LINES[harness]
    if line is None or not isinstance(session, str) or not session:
        return None
    if line.in_work_dir and not work_dir:
        return None
    return {"command": " ".join((*line.words, shlex.quote(session))),
            "folder": work_dir if line.in_work_dir else None}


__all__ = ["Line", "LINES", "resume"]
