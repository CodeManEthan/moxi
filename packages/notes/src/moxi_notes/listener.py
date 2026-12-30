"""The functions behind notes' turns listeners: the start line and the snapshot trigger.

turns imports this module in a listener thread of the session's endpoint, at a function's
first ask. It imports nothing of repo: a pass runs in a process of its own. Of notes it
imports the resolver and the settings alone before a call, never `moxi_notes.api`, whose
import costs several times the start line's own work.

`start(event)` answers a `start` with "Notes directory: <path>", or None when the session
has no notes directory. The session's folder is `event.cwd` when the event carries one
that names an existing folder by an absolute path, else `PWD` from the session's
environment under the same test, else this process's working directory. The override is
`MOXI_NOTES_DIR` from the session's environment, never this process's own. `start` is
two steps: the session's folder (`session_path`), and the line for a folder and an
environment (`start_line`).

`preview(request)` is notes' entry in turns' start count (`moxi_turns.startcost`): the
line `start_line` gives for `request.cwd` as given, there or not, and `request.env`, as
one `text` part through the start list. A folder that isn't there yet gets the notes
directory it will have: the resolver works on the path, and its look for the repository's
top goes up past the folders that aren't there. It starts nothing and writes nothing.

`fire(event)` runs at every `turn` and `gone`. It requires `snapshot.session_end` and an
agreed notes root. A `turn` is skipped when another `turn` started a
pass less than a minute ago (the runtime file `fired` keeps the time); a `gone` is never
skipped, since it is the last chance to see the session's edits. Then it starts
`moxi-notes-snapshot --settle` detached and returns: no turn and no session end waits on a
pass.
"""

from __future__ import annotations

import os

from .resolve import NOTES_DIR_ENV

#: The start line's words before the path.
LINE = "Notes directory: "
#: A `turn` within this many seconds of the last fired one starts no pass.
DEBOUNCE = 60.0
#: The runtime file whose time is the last fired `turn`.
FIRED = "fired"
#: The console script a fired pass runs.
SCRIPT = "moxi-notes-snapshot"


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


def start(event) -> str | None:
    """The start line for `event`'s session, or None."""
    return start_line(session_path(event), getattr(event, "env", None) or {})


def start_line(path: str, env) -> str | None:
    """The start line for a session in the folder `path`, an absolute path, whose
    environment is `env`: "Notes directory: <path>", with projects' warning in brackets
    where it gives one, or None with no notes directory. The override is `MOXI_NOTES_DIR`
    from `env`. Raises `ValueError` for a relative `path`, and `moxi.config.ConfigError`
    when notes' config can't be read."""
    from .resolve import notes_dir

    found = notes_dir(path, override=env.get(NOTES_DIR_ENV) or None)
    if found.dir is None:
        return None
    line = f"{LINE}{found.dir}"
    if found.warning:
        line += f" ({found.warning})"
    return line


#: The start count's row: a few words, and what the agent misses without notes' text.
PREVIEW_NOTE = "where its notes go"
PREVIEW_IF_OFF = "it won't be told where its notes go"


def preview(request) -> list | None:
    """notes' entry in turns' start count (`moxi_turns.startcost`): the start line a
    launch in `request.cwd` would get, as one `text` part, or None. The folder is taken
    as given, also one that isn't there yet, and the override comes from `request.env`;
    an empty or relative `cwd` gives None. No side effect; raises where notes' config
    can't be read."""
    from moxi_turns import StartPart

    cwd = request.cwd
    if not (isinstance(cwd, str) and cwd and os.path.isabs(cwd)):
        return None
    line = start_line(cwd, request.env)
    if line is None:
        return None
    return [StartPart(kind="text", text=line, note=PREVIEW_NOTE, if_off=PREVIEW_IF_OFF)]


def fire(event) -> None:
    """Start one detached snapshot pass for a `turn` or `gone` event."""
    import time

    from . import settings
    from .spec import AgreementUnreadable, agreed

    places = settings.read()
    if not places.settings["snapshot.session_end"]:
        return None
    try:
        looks_after_root = agreed(places.root)
    except AgreementUnreadable:
        return None
    if not looks_after_root:
        return None
    if getattr(event, "event", None) == "turn":
        from moxi import files, paths

        marker = paths.Layout(settings.MODULE).runtime_dir(create=True) / FIRED
        try:
            age = time.time() - marker.stat().st_mtime
        except OSError:
            age = None
        if age is not None and 0 <= age < DEBOUNCE:
            return None
        files.atomic_write(marker, b"")
    _spawn(places.root)
    return None


def _spawn(root) -> int:
    import moxi.paths
    import moxi.proc

    return moxi.proc.spawn([str(moxi.paths.script(SCRIPT)), "--settle"], detached=True,
                           output=os.devnull, cwd=str(root))


__all__ = ["NOTES_DIR_ENV", "LINE", "DEBOUNCE", "PREVIEW_IF_OFF", "PREVIEW_NOTE",
           "session_path", "start", "start_line", "preview", "fire"]
