"""The command each harness takes to pick a session up again.

A line is in the table only where the harness's own help text names the option or the
subcommand that takes a session id. A harness with no line answers None: nothing is made
up for it. Each line says whether its command must be run in the session's folder. Where
it must and the folder is not known, the answer is None too: a command is not handed out
without the place it works in.

* Claude Code: `claude --resume <id>`, run in the session's folder.
* Codex: `codex resume <id>`, run in any folder.
* OpenCode: `opencode --session <id>`, run in the session's folder.
* Muse Code: `muse resume <id>`, run in the session's folder.
* Pi: `pi --session <id>`, run in the session's folder, where Pi finds the id; else
  `pi --session <file>`.
* Copilot CLI: `copilot --resume <id>`, run in any folder.

The help texts name the option or the subcommand; none says where the command is run.
That part of each line rests on how the harness files its sessions: Claude Code keeps a
transcript under a folder named for the directory the session ran in, and a Codex rollout
is filed by its date and found by its thread id. OpenCode's line is taken to be like
Claude Code's. Pi files a session under a folder named for the directory it ran in, so
its line is taken to be like Claude Code's too. Pi looks for an id in one folder only
(`source.pi_session_dir`): the session folder set for it, else the one it files that
directory's sessions in. A session filed anywhere else, such as under sessions' own
`pi.root`, is handed by its file, as Pi's own resume line hands it. Copilot keeps every
session by its id in one folder of its own home, whatever directory it ran in, so its
line is taken to be like Codex's. No session was resumed to check a line.
"""

from __future__ import annotations

import os
import shlex
from dataclasses import dataclass
from typing import Any

from .shape import ANTIGRAVITY, CHAT, CLAUDE, CODEX, COPILOT, GROK, MUSE, OPENCODE, PI


@dataclass(frozen=True)
class Line:
    """One harness's resume command: the words before the session id, and whether the
    command is run in the session's folder."""

    words: tuple[str, ...]
    in_work_dir: bool


#: The resume command of each harness that has one.
LINES: dict[str, Line | None] = {
    CHAT: None,
    CLAUDE: Line(("claude", "--resume"), in_work_dir=True),
    CODEX: Line(("codex", "resume"), in_work_dir=False),
    OPENCODE: Line(("opencode", "--session"), in_work_dir=True),
    MUSE: Line(("muse", "resume"), in_work_dir=True),
    GROK: Line(("grok", "--resume"), in_work_dir=True),
    ANTIGRAVITY: None,
    PI: Line(("pi", "--session"), in_work_dir=True),
    COPILOT: Line(("copilot", "--resume"), in_work_dir=False),
}


def resume(harness: str, session: Any, work_dir: str | None = None,
           path: str | None = None) -> dict[str, Any] | None:
    """`{"command", "folder"}` for picking `session` up again in `harness`. None for a
    harness with no line in the table, for a session with no id, and for a harness whose
    command must be run in the session's folder when `folder` is not known.

    `path` is the session's file. A Pi session whose file lies outside the folder Pi
    looks in for its id is given by `path` in place of its id.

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
    named = path if harness == PI and path and not _pi_finds(path, work_dir) else session
    return {"command": " ".join((*line.words, shlex.quote(named))),
            "folder": work_dir if line.in_work_dir else None}


def _pi_finds(path: str, work_dir: str | None) -> bool:
    """Whether Pi, run in `work_dir`, finds the session filed at `path` by its id: the
    file lies in the folder Pi looks in, the two compared as Pi compares paths."""
    from .source import pi_session_dir

    def key(where: str) -> str:
        return os.path.normcase(os.path.abspath(where))

    if not work_dir:
        return False
    return key(os.path.dirname(path)) == key(str(pi_session_dir(work_dir)))


__all__ = ["Line", "LINES", "resume"]
