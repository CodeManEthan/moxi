"""Seats' comms names: whose name a name is, and under which name a launch went.

A seat's name is its preset's `identity`, in the scope a launch of it binds
(`agent_names.launch_scope`, with the presets file's `[defaults]`). A seat preset that
sets no `identity` takes no name here, and a project preset's names are no seat's.

Two names, each with its scope, are compared by their qualified names
(`agent_names._qualified`): no scope, an empty scope and `global` give the bare name, any
other scope `name@scope`. Two names differ only when their qualified names differ.

    seat_name(name, scope, request_id) -> SeatName | None  # the read `api.seat_name` gives
    seats_taking(found, qualified) -> tuple[str, ...]      # the seats a name is
    is_agent(env) -> bool                                   # whether an agent runs this process
    is_persons_launch(request, env) -> bool                 # whether a person started a launch
    refusal(request, resolved, caller, env) -> SeatNameTaken | None  # the launch check

**The launch check** refuses a launch that types a seat's name for itself, without going
through that seat, when an agent makes it outside Home. It asks, in this order, and the
first "no" lets the name through: is the name typed (`presets.TYPED`)? Is it a seat's?
Does the launch go some other way than through that seat (`request.seat` is not one of
the seats that take it)? Did the asker make the launch itself, outside Home (not a
request from Home, `from_page`, and not one the launcher makes: a replay or a child)?
Is the process an agent's (`is_agent`)?

**Whether a person started a launch** (`is_persons_launch`) is answered once for a launch,
by the first line that fits: a child, a queued run, a relaunch run's launch, or one asked
from another machine is nobody's; one from the launcher page (`from_page`) is a person's; one
`moxi launcher`'s own command line asks for (`from_cli`: run, preview, resume) is a
person's when its environment has no queue stamp (`QUEUE_RUN_ENV`) and the core's person
test says so (`moxi.terminal.person`: a terminal on both standard streams, and no harness
and nothing Moxi started above the process); every other launch is nobody's, a test that
raises included. A relaunch, recycle, keep-warm or restore the launcher makes itself, a
detached job's and a Python caller's launch carry neither mark, so they are nobody's.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from moxi import modules, terminal
from moxi.config import ConfigError

# keep-sorted start
from . import presets
from . import store
from .agent_names import _load_projects
from .agent_names import _qualified
from .agent_names import launch_scope
from .catalog import Refused
from .counting import QUEUE_RUN_ENV
# keep-sorted end

#: `SeatName.launched_as`: the launch with the request id took the name asked for.
SAME = "same"
#: It took another name, or none.
OTHER = "other"
#: No request id was given.
UNLAUNCHED = "unlaunched"
#: The launch log has no launch with the request id, or there is no launch log.
UNKNOWN = "unknown"


@dataclass(frozen=True)
class SeatName:
    """A name some seat takes. `seats` names the seat presets that take it, sorted;
    `launched_as` is `same`, `other`, `unlaunched` or `unknown` for the launch asked about;
    `launched_name` is the qualified name that launch took, None when there is no such
    launch or it took no name."""

    seats: tuple[str, ...]
    launched_as: str
    launched_name: str | None = None


class SeatNameTaken(Refused):
    """A launch an agent makes types a seat's name without going through that seat."""

    code = "seat-name"

    def __init__(self, name: str, seat: str):
        self.name, self.seat = name, seat
        super().__init__("identity", f"{name} is the name of seat {seat}",
                         f"launch it with: moxi launcher run --seat {seat}, "
                         "or pick another name")


def seats_taking(found: presets.Presets, qualified: str) -> tuple[str, ...]:
    """The seat presets of `found` whose name is `qualified`, sorted."""
    taking = []
    for name, seat in found.seats.items():
        raw = seat.values.get("identity")
        if (isinstance(raw, str) and raw
                and _qualified(raw, launch_scope(seat, found.defaults)) == qualified):
            taking.append(name)
    return tuple(sorted(taking))


def seat_name(name: str, scope: str | None = None, request_id: str | None = None, *,
              timeout_s: float = 1.0,
              env: Mapping[str, str] | None = None) -> SeatName | None:
    """Whether `name` in `scope` is a seat's name, and the name the launch `request_id`
    took. `name` may come qualified (`name@scope`) when `scope` is None. None when no seat
    takes it; the presets are read first, so then no launch log is opened.

    Raises `moxi.config.ConfigError` when the presets file can't be read, `store.Busy` when
    the launch log is held past `timeout_s` seconds, and `moxi.store.StoreTooNew` when a
    newer launcher wrote it. Writes nothing but an older log's schema update."""
    qualified = _qualified(name, scope)
    seats = seats_taking(presets.read(env=env), qualified)
    if not seats:
        return None
    if not request_id:
        return SeatName(seats, UNLAUNCHED)
    with store.reading(timeout=timeout_s, env=env) as conn:
        row = None if conn is None else store.get(conn, request_id)
    if row is None:
        return SeatName(seats, UNKNOWN)
    launched = _qualified(row.identity, row.scope) if row.identity else None
    return SeatName(seats, SAME if launched == qualified else OTHER, launched)


def is_agent(env: Mapping[str, str] | None = None) -> bool:
    """Whether this process is an agent's: `moxi.terminal.agent` names a harness, or `env`
    carries the queue's stamp on a command job's run (`QUEUE_RUN_ENV`, not empty). Every
    other process is a person's, one whose process walk can't go on among them. `env`
    defaults to this process's environment."""
    if (os.environ if env is None else env).get(QUEUE_RUN_ENV):
        return True
    return terminal.agent() is not None


def is_persons_launch(request: Any, *, env: Mapping[str, str] | None = None) -> bool:
    """Whether a person started the launch `request` asks for (module doc). `env` is the
    asking process's environment, read for the queue's stamp; None reads this process's.
    The person test (`allow.person`) runs only for a request the command line marks."""
    if (getattr(request, "child", None) is not None or _queued(request)
            or getattr(request, "run", None) is not None
            or getattr(request, "remote", None) is not None):
        return False
    if getattr(request, "from_page", False):
        return True
    if not getattr(request, "from_cli", False):
        return False
    if (os.environ if env is None else env).get(QUEUE_RUN_ENV):
        return False
    from . import allow

    return allow.person()


def _queued(request: Any) -> bool:
    """Whether the run queue made the launch: its agent run, a headless run's job or a
    queued run's stop."""
    return bool(getattr(request, "queued", False) or getattr(request, "queue_job", None)
                or getattr(request, "queue_stop", None))


def _launcher_made(request: Any) -> bool:
    """Whether the launch is asked on Home or made by the launcher itself: a replay (a
    relaunch, restore, resume or fork) or a fired or called child."""
    return bool(getattr(request, "from_page", False) or getattr(request, "replay", False)
                or getattr(request, "child", None) is not None)


def refusal(request: Any, resolved: Any, caller: Mapping[str, str], *,
            env: Mapping[str, str] | None = None) -> SeatNameTaken | None:
    """The launch check (module doc): the refusal of `resolved`'s name, else None.
    `caller` is the asking process's environment, `env` the one the presets file is found
    by. A presets file that can't be read adds nothing: the launch fails on it in its own
    words."""
    if not resolved.identity or (resolved.sources or {}).get("identity") != presets.TYPED:
        return None
    try:
        found = presets.read(env=env)
    except ConfigError:
        return None
    qualified = _qualified(resolved.identity, resolved.scope)
    seats = seats_taking(found, qualified)
    if not seats or getattr(request, "seat", None) in seats or _launcher_made(request):
        return None
    if not is_agent(caller):
        return None
    return SeatNameTaken(qualified, seats[0])


def typed_lead_hint(request: Any, resolved: Any, *,
                    env: Mapping[str, str] | None = None) -> str | None:
    """Point a person who typed a project's lead name to its seat."""
    if (not getattr(request, "from_cli", False) or _launcher_made(request)
            or not resolved.identity or (resolved.sources or {}).get("identity") != presets.TYPED
            or not is_persons_launch(request, env=env)):
        return None
    qualified = _qualified(resolved.identity, resolved.scope)
    try:
        seats = seats_taking(presets.read(env=env), qualified)
    except ConfigError:
        return None
    if len(seats) != 1 or getattr(request, "seat", None) in seats:
        return None
    projects, _ = _load_projects(modules.available)
    if not any(str(project.lead or "").casefold() == resolved.identity.casefold()
               for project in (projects or {}).values()):
        return None
    return f"{qualified} has settings of its own; --seat {seats[0]} starts it with them"
