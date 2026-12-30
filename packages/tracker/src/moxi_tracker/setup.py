"""Tracker's `SETUP`, run at every `moxi install tracker`, every upgrade and every
`--setup-only`: its one step puts `tracker` at the end of a turns start list the person
set, once per home.

turns' default `start.order` names `tracker`, last, so a person who never set the list
needs nothing. A person who set it keeps their own list, and the first install of the
tracker in a home adds `tracker` at its end. From then on the list is the person's: a
later install or upgrade leaves it alone, and one who takes `tracker` off keeps it off.

"Once" is kept by a marker, `start-list.json` in the tracker's state directory (the
announcement's `start-list` store), holding when the step finished and whether it added
`tracker`. Its presence means the step has run in this home. In order:

1. With the marker present, nothing is done and nothing printed.
2. With turns' config failing turns' own check, the list is left alone and no marker is
   written, so the next install tries again; one line names `moxi doctor turns`, and the
   install goes on.
3. With a turns whose default list doesn't name `tracker` (one older than the tracker's
   place on it) and no list of the person's own, the list is left alone and no marker is
   written, so the install after turns' update finishes the step; one line says to update
   turns, and the install goes on.
4. With turns not installed, a `start.order` read from turns' default and not from the
   person's file, a list already holding `tracker`, or a list the person emptied, nothing
   changes.
5. Otherwise the list is written with `tracker` at its end, through
   `moxi.config.set_value`, and one line says so with the command that takes it off.
6. Once 4 or 5 has finished, the marker is written, atomically. A write that fails (the
   turns file stays locked, or turns' check refuses the list) fails `SETUP`, writing no
   marker, and the core's line says to run the install again.

turns is an optional neighbour: it is reached only through `moxi.modules`, so a home
without it, or with a turns that doesn't load, fails nothing here.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from moxi import exit as codes

MODULE = "tracker"
TURNS = "turns"
ORDER_KEY = "start.order"
#: The store the marker is, in the announcement's `STORES`.
MARKER_STORE = "start-list"
MARKER_FILE = "start-list.json"
#: Who the write names in the config history.
BY = "tracker"
ADDED_LINE = (f"added {MODULE} to the end of turns' start.order; moxi config set turns "
              f"start.order --remove {MODULE} takes it off")
OLD_TURNS_LINE = (f"turns' start list doesn't name {MODULE} yet, so a switched-on launch "
                  f"may get no start line from it; update turns, and the next install of "
                  f"{MODULE} finishes this step")


def marker_path() -> Path:
    """The marker's file in the tracker's state directory in this home."""
    from moxi import paths

    return paths.Layout(MODULE).state_dir() / MARKER_FILE


def _turns_order() -> tuple[str, list[str] | None, str | None]:
    """What turns' settings say of the start list: `("absent", None, None)` with turns
    not installed, `("unread", None, why)` when its config can't be read, else
    `(source, order, None)`, `source` being where the list comes from."""
    from moxi import config, modules

    found = modules.load(TURNS)
    if found.state == modules.ABSENT:
        return "absent", None, None
    if found.state != modules.PRESENT:
        return "unread", None, found.reason or f"turns is {found.state}"
    try:
        schema = config.schema_for(found)
        settings = config.load(TURNS, schema)
        return settings.source(ORDER_KEY), list(settings[ORDER_KEY]), None
    except (config.ConfigError, KeyError) as exc:
        return "unread", None, str(exc)


def _write_marker(*, added: bool) -> None:
    from moxi import files

    path = marker_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())  # noqa: MX7 -- a stored UTC stamp
    files.atomic_write(path, json.dumps({"finished_at": stamp, "added": added}) + "\n")


def run(*, say=print) -> int:
    """The start-list step; 0 when it finished or is to be tried again at the next
    install, 1 when its write failed."""
    from moxi import config

    if marker_path().exists():
        return codes.OK
    source, order, why = _turns_order()
    if source == "unread":
        say(f"{MODULE}: turns' config doesn't read ({why}), so turns' start.order was left "
            f"alone; moxi doctor turns names the fix, and the next install of {MODULE} "
            "tries again")
        return codes.OK
    if source == config.DEFAULT and MODULE not in order:
        say(f"{MODULE}: {OLD_TURNS_LINE}")
        return codes.OK
    added = False
    if source == config.FILE and order and MODULE not in order:
        try:
            config.set_value(TURNS, ORDER_KEY, [*order, MODULE], by=BY)
        except config.ConfigError as exc:
            say(f"{MODULE}: turns' start.order was not changed: {exc}")
            return codes.ERROR
        say(f"{MODULE}: {ADDED_LINE}")
        added = True
    _write_marker(added=added)
    return codes.OK


def setup() -> int:
    """The tracker's `SETUP`."""
    return run()


__all__ = ["ADDED_LINE", "BY", "MARKER_FILE", "MARKER_STORE", "MODULE", "OLD_TURNS_LINE",
           "marker_path", "run", "setup"]
