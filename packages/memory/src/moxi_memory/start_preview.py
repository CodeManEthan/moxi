"""memory's entry in turns' start count (`moxi_turns.startcost`): what a launch's start
would give the agent, worked out before the launch.

`preview(request)` answers with the start line as one `text` part, and the list as a
second one when there is a list, both by the functions memory's `start` and `lists` rows
use (`listener.start_line`, `listener.listed`). Each part goes through the start list
(`start-list`), is not kept and is the same for every harness.

- **The name** is `request.name`, with `@` and the launch's setting `scope` behind it
  where a scope other than `global` is set and the name has none, as comms writes a name
  in full. It counts only while comms is installed with the interface memory speaks
  (`links.COMMS_INTERFACE`), found by its announcement without loading comms: without
  comms a start knows no name either. An agent with a name gets its own last sessions;
  without one, the project's.
- **The folder** is `request.cwd` as given, also one that isn't there yet: the label
  comes from the path alone (`labels.project_label`). An empty or relative one gives no
  label, and the preview never looks at `PWD` or this process's folder.
- **What the launch refuses** comes from `request.env`, by the same `listener.refused`:
  refused both `moxi memory search` and `moxi sessions read`, no part at all; refused
  `moxi sessions read`, no list.
- **The store** is read by `state.read_quietly`, waited for `listener.ROW_WAIT` as a start
  waits for it, and the query by `listener.QUERY_WAIT`, within one `listener.DEADLINE`. No
  store, no session table yet or a store of a newer memory gives no list, as at a start.
  A store locked past the wait, or one that can't be read, raises, and turns shows the
  row as unknown.
- **The sessions' lines** are read by the call a start makes
  (`listing.read_descriptions`), for `listener.DESCRIPTIONS_WAIT` at most. A line that is
  missing, late or unreadable is left out of its row, as at a start. sessions finds its
  store by this process's environment, not by `request.env`.
- **`most_chars`**, for an agent with a name, is its text with `listener.SHOWN` sessions
  listed, each with a whole id, the widest time and a line of `LINE_MAX_CHARS`
  characters, as `listener.format_lists` writes them. With no list, the line's part
  carries all of it, turns' separator (`START_JOIN`) included; with a list, the line's part its own
  length and the list's part the rest. Never less than a part's text. Refused
  `moxi sessions read`, it is the line's own length. A session without a name gets none.

A preview writes nothing: no row, no identity, no ledger of a snapshot seat
(`listener.record_seat`). The stores it reads, and changes in a `-wal` file not folded
into them yet, keep their bytes; SQLite's own `-shm` file and an empty `-wal` file may
stay beside a store. It uses no network and memory logs nothing. Its one process is the
one secrets scans the lines in where RE2 isn't installed (`moxi_secrets.fallback`), as at
a start. turns' start-text stamp in `request.env` is not read: turns takes the text away
itself.

Imports nothing beyond the standard library at load; `preview` imports turns' part type
when it is called.
"""

from __future__ import annotations

import time

#: The most characters sessions keeps of a session's line
#: (`moxi_sessions.descriptions.LINE_MAX_CHARS`, which sessions' API doesn't offer).
LINE_MAX_CHARS = 120
#: A session id at its whole length, a UUID's, for `most_chars`.
WHOLE_ID_CHARS = 36
#: What turns puts between two start texts of a package, as it joins the answers of two
#: start rows.
START_JOIN = "\n\n"
#: The comms scope that writes a name bare.
GLOBAL_SCOPE = "global"
#: The row's few words, and what the agent misses without memory's text.
NOTE = "past sessions and how to search them"
IF_OFF = "it won't be told that it can search past sessions, or which ones were its own"
IF_OFF_NAMELESS = "it won't be told that it can search past sessions"


def preview(request) -> list | None:
    """memory's start preview for the launch `request` (a `moxi_turns.PreviewRequest`):
    the start line's part and the list's part, or None for nothing. Writes nothing;
    raises where the store can't be read."""
    from moxi_turns import StartPart

    from . import listener

    search = not listener.refused(request, listener.SEARCH_COMMAND)
    read = not listener.refused(request, listener.READ_COMMAND)
    if not (search or read):
        return None
    label = listener.label_of(request.cwd)
    line = listener.start_line(label, search=search, read=read,
                               listed=not listener.refused(request, listener.LIST_COMMAND))
    name = full_name(request)
    if_off = IF_OFF if name is not None else IF_OFF_NAMELESS
    text = _listed(request, name, label) if read else None
    line_most = list_most = None
    if name is not None:
        if not read:
            line_most = len(line)
        elif text is None:
            line_most = len(line) + len(START_JOIN) + most_list_chars(name)
        else:
            line_most = len(line)
            list_most = len(START_JOIN) + max(most_list_chars(name), len(text))
    parts = [StartPart(kind="text", text=line, most_chars=line_most, note=NOTE,
                       if_off=if_off)]
    if text is not None:
        parts.append(StartPart(kind="text", text=text, most_chars=list_most, note=NOTE,
                               if_off=if_off))
    return parts


def full_name(request) -> str | None:
    """The agent's name as comms writes it in full, or None: no name, or no comms
    installed with the interface memory speaks."""
    name = getattr(request, "name", None)
    if not (isinstance(name, str) and name.strip()) or not _comms_names():
        return None
    scope = (getattr(request, "settings", None) or {}).get("scope")
    if "@" in name or not isinstance(scope, str) or scope.strip() in ("", GLOBAL_SCOPE):
        return name
    return f"{name}@{scope}"


def _comms_names() -> bool:
    """Whether comms is installed with the interface memory speaks, by its announcement
    alone (`moxi.modules.announced`)."""
    from moxi import modules

    from . import links

    found = modules.announced(links.COMMS)
    return found.state == modules.PRESENT and links.COMMS_INTERFACE in found.interfaces


def _listed(request, name: str | None, label: str | None) -> str | None:
    """The list a start would give, its lines included, read from the store of
    `request.env` as it is; None for no list."""
    from . import listener, state

    if name is None and not label:
        return None
    clock = listener._Clock(listener.DEADLINE)
    return state.read_quietly(
        lambda conn: listener.listed(conn, name, label, clock), request.env,
        timeout_s=listener.ROW_WAIT)


def most_list_chars(name: str) -> int:
    """The most characters `name`'s list grows to: `listener.SHOWN` sessions, each with a
    whole id, the widest time and a line of `LINE_MAX_CHARS` characters."""
    from . import listener, table
    from .clock import show

    now = time.time()
    widest = max((now + hour * 3600 for hour in range(24)), key=lambda at: len(show(at)))
    rows = [table.Listed("claude", f"{n:0{WHOLE_ID_CHARS}d}", widest, name)
            for n in range(listener.SHOWN)]
    lines = {(r.harness, r.session_id): "x" * LINE_MAX_CHARS for r in rows}
    return len(listener.format_lists(name, rows, None, (), lines) or "")


__all__ = ["GLOBAL_SCOPE", "IF_OFF", "IF_OFF_NAMELESS", "LINE_MAX_CHARS", "NOTE",
           "START_JOIN", "WHOLE_ID_CHARS", "full_name", "most_list_chars", "preview"]
