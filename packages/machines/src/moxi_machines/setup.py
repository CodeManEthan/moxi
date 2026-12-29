"""machines' `SETUP`, run at every `moxi install machines`, every upgrade and every
`--setup-only`: its one step puts `machines` on a turns start list the user set, once per
home.

The list only sets the start line's place among the start texts: turns asks machines
for the line with `machines` on the list or off it, and an unlisted module's text comes
after the listed entries'. turns' default `start.order` already names `machines`, so a
user who never set the list needs nothing. A user who set it keeps their own list, and
the first install of machines in a home adds `machines` to it. From then on the list is
the user's: a later install or upgrade leaves it alone.

"Once" is kept by a marker, `start-list.json` in machines' state directory (the
announcement's `start-list` store), holding when the step finished and whether it added
`machines`. Its presence means the step has run in this home. In order:

1. With the marker present, nothing is done and nothing printed.
2. With turns' config failing turns' own check, the list is left alone and no marker is
   written, so the next install tries again; one line names `moxi doctor turns`, and the
   install goes on.
3. With turns not installed, a `start.order` read from turns' default and not from the
   user's file, or a list already holding `machines`, nothing changes.
4. Otherwise the list is written with `machines` after `memory`, or at the end when
   `memory` isn't listed, through `moxi.config.set_value`, and one line says so.
5. Once 3 or 4 has finished, the marker is written, atomically. A write that fails (the
   turns file stays locked, or turns' check refuses the list) fails `SETUP`, writing no
   marker, and the core's line says to run the install again.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from moxi import exit as codes

MODULE = "machines"
TURNS = "turns"
ORDER_KEY = "start.order"
#: The store the marker is, in the announcement's `STORES`.
MARKER_STORE = "start-list"
MARKER_FILE = "start-list.json"
#: Who the write names in the config history.
BY = "machines"
ADDED_LINE = (f"added {MODULE} to turns' start.order; moxi config set turns start.order "
              f"--remove {MODULE} takes it off")


def marker_path() -> Path:
    """The marker's file in machines' state directory in this home."""
    from moxi import paths

    return paths.Layout(MODULE).state_dir() / MARKER_FILE


def placed(order: list[str]) -> list[str]:
    """`order` with `machines` after `memory`, or at the end when `memory` isn't in it."""
    if "memory" in order:
        at = order.index("memory") + 1
        return [*order[:at], MODULE, *order[at:]]
    return [*order, MODULE]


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
    except config.ConfigError as exc:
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
            "alone; moxi doctor turns names the fix, and the next install of machines "
            "tries again")
        return codes.OK
    added = False
    if source == config.FILE and MODULE not in order:
        try:
            config.set_value(TURNS, ORDER_KEY, placed(order), by=BY)
        except config.ConfigError as exc:
            say(f"{MODULE}: turns' start.order was not changed: {exc}")
            return codes.ERROR
        say(f"{MODULE}: {ADDED_LINE}")
        added = True
    _write_marker(added=added)
    return codes.OK


def setup() -> int:
    """machines' `SETUP`."""
    return run()


__all__ = ["MODULE", "MARKER_STORE", "MARKER_FILE", "BY", "ADDED_LINE", "marker_path",
           "placed", "run", "setup"]
