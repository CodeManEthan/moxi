"""What a stop or restart of slots' server ends, and the rule that lets it go.

Stopping or restarting slots' server (`slots/server`) ends every session, open slot and
job in its slots. No other module declares what its daemon's stop ends, so the row is
known by its id. Both services' page (`moxi_services.pagehandlers`) and the
`moxi services stop` and `restart` command read what is in use through slots' own API
(`read_ends`), count it (`in_use`) and judge a stop by one rule (`refusal`): it goes when
nothing is in use, or when what is in use now is no more than the person was shown, or
when the slots could not be read and the person confirmed that warning. A count that
could not be read is never 0: it may be any number.

Like the page, this module reaches slots only through `moxi.modules.load`.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Mapping
from typing import Any

from moxi import modules

from . import verdict
from .rows import ModuleRow

#: The one row whose stop and restart end what runs in the slots: slots' server, by its
#: id. No other module declares what its daemon's stop ends.
SLOTS_SERVER = "slots/server"
#: What a stop or restart of slots' server is told when more runs in its slots than the
#: person was shown.
SLOTS_IN_USE = "Something is running in its slots now."
#: What a stop or restart of slots' server is told when its slots couldn't be read and the
#: person did not confirm that.
SLOTS_UNREAD = "Moxi can't read the slots, so stopping it may end sessions in them."
#: Seconds `read_ends` waits for slots' API, unless its caller gives its own.
READ_S = 10.0

log = logging.getLogger("moxi.services.slots")

_logged: set[type] = set()
_logged_lock = threading.Lock()


def ends_slots(row) -> bool:
    """True for slots' server, whose stop and restart end what runs in the slots."""
    return isinstance(row, ModuleRow) and row.id == SLOTS_SERVER and row.kind == "daemon"


def unread(why: str) -> dict[str, Any]:
    """A read that didn't answer: its counts are null, never 0, since what is in use is
    not known."""
    return {"read": False, "why": why, "sessions": None, "open": None, "jobs": None}


def _count_ends(api: Any) -> dict[str, Any]:
    listing = api.list_slots()
    if not listing.ok:
        return unread(f"slots couldn't be read: {listing.why}")
    try:
        running = sum(1 for found in api.jobs() if found.running)
    except Exception as exc:  # noqa: BLE001 - an unread count is said, never raised
        return unread(f"slots' jobs couldn't be read ({type(exc).__name__})")
    sessions, open_slots = [], 0
    for found in (*listing.slots, *listing.unregistered):
        if found.state == "missing":
            continue
        if found.state == "occupied":
            sessions.append({"slot": found.number, "label": found.label or None})
        elif not found.idle:
            open_slots += 1
    return {"read": True, "why": None, "sessions": sessions, "open": open_slots,
            "jobs": running}


def read_ends(*, timeout_s: float = READ_S) -> dict[str, Any]:
    """What a stop of slots' server would end now, from slots' own API, counted as slots'
    uninstall check counts it: each occupied slot a session, with its number and label;
    each other slot not missing and not idle an open slot; each running job. `read` is
    False, with `why` and null counts, when slots' API does not load, its listing could
    not be read, its jobs could not be read, or it did not answer within `timeout_s`."""
    found = modules.load("slots", interface=1)
    if not found.ok:
        return unread(f"slots' API couldn't be loaded: {found.reason}")
    try:
        done, value = verdict.within(lambda: _count_ends(found.api), timeout_s)
    except Exception as exc:  # noqa: BLE001 - an unread count is said, never raised
        _log_once(exc)
        return unread(f"slots couldn't be read ({type(exc).__name__})")
    if not done:
        return unread(f"slots did not answer within {timeout_s:g} s")
    return value


def in_use(read: Mapping[str, Any]) -> int | None:
    """How many things `read_ends` found in use: sessions, open slots and jobs; None when
    it couldn't read them, which may be any number."""
    if not read["read"]:
        return None
    return len(read["sessions"]) + read["open"] + read["jobs"]


def refusal(count: int | None, *, ends: int | None = None,
            ends_unread: bool = False) -> str | None:
    """Why a stop or restart of slots' server may not go now, or None when it may.

    `count` is `in_use` of a read made now. `ends` is the count the person was shown,
    None for none; `ends_unread` True when the person was told the slots couldn't be read
    and went on. It goes when nothing is in use, when what is in use is at most `ends`,
    or when the read did not answer and `ends_unread` is True. Else it is `SLOTS_UNREAD`
    for a read that did not answer, and `SLOTS_IN_USE` for one that found more than was
    shown, `ends_unread` included: a confirmed warning that the slots couldn't be read
    covers no count read since."""
    if count is None:
        return None if ends_unread else SLOTS_UNREAD
    if count == 0 or (ends is not None and count <= ends):
        return None
    return SLOTS_IN_USE


def _plural(count: int, word: str, words: str) -> str:
    return f"{count} {word if count == 1 else words}"


def what_ends(read: Mapping[str, Any]) -> str:
    """What a stop of slots' server ends, as a person reads it: the counts of a read that
    answered, or, with no number, that the slots couldn't be read and why."""
    if not read["read"]:
        return f"{SLOTS_UNREAD} ({read['why']})"
    sessions = _plural(len(read["sessions"]), "session", "sessions")
    open_slots = _plural(read["open"], "open slot", "open slots")
    jobs = _plural(read["jobs"], "job", "jobs")
    return (f"Stopping slots' server ends {sessions}, {open_slots} and {jobs} in its "
            "slots.")


def _log_once(err: BaseException) -> None:
    with _logged_lock:
        first = type(err) not in _logged
        _logged.add(type(err))
    if first:
        log.error("reading slots' listing failed (%s)", type(err).__name__, exc_info=err)


__all__ = [
    # keep-sorted start
    "READ_S",
    "SLOTS_IN_USE",
    "SLOTS_SERVER",
    "SLOTS_UNREAD",
    "ends_slots",
    "in_use",
    "read_ends",
    "refusal",
    "unread",
    "what_ends",
    # keep-sorted end
]
