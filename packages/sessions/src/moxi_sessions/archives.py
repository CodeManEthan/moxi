"""Archive folders: older transcripts kept outside a harness's own root, and whether each
answers now.

sessions' config names them per harness, `claude.archives` and `codex.archives`, each a
list of folders laid out as that harness lays out its root (Claude Code's
`<project>/<session>.jsonl`, Codex's `YYYY/MM/DD/rollout-...jsonl`). OpenCode has none: its
records are one database the harness keeps. A folder is read after the live root, in the
order named (`find.corpus`, `find.find(..., include_archives=True)`).

**sessions never writes, creates, moves, renames, deletes or locks anything in an archive
folder, and never changes a mode there.** It opens files there read only. The harness
doesn't know the folder, and nothing cleans it but whoever keeps it.

**The answer test** is the core's (`moxi.archives`): a folder answers when it can be
listed within `archives.answer_wait_s` (5 seconds by default), tested in a child process,
every folder a call asks about tested together, one wait at most however many don't
answer. A folder that isn't absolute by the core's rule (`moxi.archives.absolute`: `/...`
on Linux and macOS; a drive path such as `E:\\old` or a UNC path such as
`\\\\nas\\old` on Windows) is offline untested; one that is absent, isn't a directory,
raises an error, or gives no answer in time is offline, with the reason. Offline is not
gone: no caller may read a session as absent from an offline folder. A process keeps each
folder's answer for `KEEP_S` seconds, so the calls of one read or walk test each folder
once; `fresh=True` takes no kept answer.

This module keeps what is sessions' own: which folders are its archives (`archive_dirs`),
its wait key (`WAIT_KEY`, `configured_wait_s`), and `archive_answers` reading that key when
no wait is given. `ArchiveAnswer`, `forget`, `KEEP_S` and `NO_ANSWER` are the core's own
objects.

What the wait doesn't bound: once a folder answered, its listing and reads run in the
calling process, and a mount that stops answering partway can hang that call.
"""

from __future__ import annotations

import os
from collections.abc import Iterable

from moxi import archives as _core
from moxi.archives import KEEP_S, NO_ANSWER, ArchiveAnswer, forget

from .shape import ANTIGRAVITY, CHAT, CLAUDE, CODEX, COPILOT, GROK, MUSE, OPENCODE, PI

#: Each harness's archive key in sessions' config; None for a harness with none.
ARCHIVE_KEYS = {CHAT: None, CLAUDE: "claude.archives", CODEX: "codex.archives", OPENCODE: None,
                MUSE: None, GROK: None, ANTIGRAVITY: None, PI: None, COPILOT: None}
#: The key holding how long a call waits for its folders' answers, in seconds.
WAIT_KEY = "archives.answer_wait_s"


def archive_dirs(harness: str) -> tuple[str, ...]:
    """`harness`'s archive folders as sessions' config names them, in order, `~` expanded
    and normalized by their text alone (a trailing `/`, `//` and `.` dropped, `x/..`
    folded), no link resolved; none for OpenCode. A folder named twice, in either
    spelling, is kept once. Raises `moxi.config.ConfigError` when the config file cannot
    be read."""
    try:
        key = ARCHIVE_KEYS[harness]
    except KeyError:
        raise ValueError(f"{harness!r} is not a harness sessions reads") from None
    if key is None:
        return ()
    from .settings import current

    out: list[str] = []
    for item in current()[key]:
        path = os.path.normpath(os.path.expanduser(item) if item.startswith("~") else item)
        if path not in out:
            out.append(path)
    return tuple(out)


def configured_wait_s() -> float:
    """`archives.answer_wait_s`, read at each call. Raises `moxi.config.ConfigError` when the
    config file cannot be read."""
    from .settings import current

    return float(current()[WAIT_KEY])


def archive_answers(paths: Iterable[str], *, fresh: bool = False,
                    wait_s: float | None = None) -> dict[str, ArchiveAnswer]:
    """Each folder's answer, keyed by the folder as given, by the core's test
    (`moxi.archives.archive_answers`), waiting at most `wait_s` seconds for all of them
    together (config `archives.answer_wait_s` when None). Never raises for what a folder
    does; raises `moxi.config.ConfigError` when `wait_s` is None and the config file
    cannot be read."""
    wanted = list(paths)
    wait = configured_wait_s() if wait_s is None else float(wait_s)
    return _core.archive_answers(wanted, fresh=fresh, wait_s=wait)


__all__ = ["ARCHIVE_KEYS", "WAIT_KEY", "KEEP_S", "NO_ANSWER", "ArchiveAnswer", "archive_dirs",
           "configured_wait_s", "archive_answers", "forget"]
