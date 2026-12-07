"""The functions behind directories' turns listeners: the start line.

turns imports this module in a listener thread of the session's endpoint, at a function's
first ask.

`start(event)` answers a `start` with one line per enabled kind whose `start_line` is not
empty and whose lookup gives the session a folder, in kind order, joined by newlines; None
when no kind answers. The line is the kind's `start_line` with `{dir}` replaced by the
folder as literal text. A lookup warning follows it in square brackets, and a kind with a
cap whose last measured size (the pass's record, `state`) is past it ends with
`[over its size cap]`; nothing is walked. The lookup is one `lookup.kind_dirs` call, so
projects is read once whatever the number of kinds. A kinds file that can't be read gives
one line saying so instead.

The session's folder is `event.cwd` when the event carries one that names an existing
folder by an absolute path, else `PWD` from the session's environment under the same test,
else this process's working directory.
"""

from __future__ import annotations

import os

#: What a kind over its cap ends its line with.
OVER_CAP = "[over its size cap]"
#: The line when the kinds file can't be read.
UNREADABLE = ("Directory kinds: none named here, the kinds file can't be read ({problem}); "
              "moxi doctor directories says more")


def _session_dir(value) -> str | None:
    if not isinstance(value, str) or not value or "\0" in value:
        return None
    if not os.path.isabs(value) or not os.path.isdir(value):
        return None
    return os.path.normpath(value)


def session_path(event) -> str:
    """The session's folder: `event.cwd`, then `PWD` from its environment, then this
    process's working directory."""
    env = getattr(event, "env", None) or {}
    return (_session_dir(getattr(event, "cwd", None)) or _session_dir(env.get("PWD"))
            or os.getcwd())


def lines(path: str) -> list[str]:
    """The start lines for a session in `path`. Raises `moxi.config.ConfigError` when the
    kinds file can't be read."""
    from . import kinds, lookup, state

    by_name = {kind.name: kind for kind in kinds.read()}
    out = []
    for name, found in lookup.kind_dirs(path).items():
        kind = by_name[name]
        if found.dir is None or not kind.start_line:
            continue
        line = kind.start_line.replace(kinds.DIR_FIELD, str(found.dir))
        if found.warning:
            line += f" [{found.warning}]"
        if kind.cap_mib > 0 and state.over_cap(
                kind.cap_mib, state.measured_bytes(state.read(name))):
            line += f" {OVER_CAP}"
        out.append(line)
    return out


def start(event) -> str | None:
    """The start lines for `event`'s session, or None."""
    from moxi.config import ConfigError

    try:
        found = lines(session_path(event))
    except ConfigError as exc:
        return UNREADABLE.format(problem=exc.problem)
    return "\n".join(found) or None


__all__ = ["OVER_CAP", "UNREADABLE", "session_path", "lines", "start"]
