"""Place a tracker command by its own stamps and the processes above it."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum

from moxi import modules, terminal

TRACKER_ACCESS_ENV = "MOXI_TRACKER_ACCESS"

# Read these stamps even if the launcher that set them is in another installation.
_QUEUE_RUN_ENV = "MOXI_LAUNCHER_QUEUE_RUN"
_LAUNCH_REQUEST_ENV = "MOXI_LAUNCHER_REQUEST"


class Caller(Enum):
    SWITCHED_ON = 1
    REFUSED = 2
    PERSON_SIDE = 3
    PERSON = 4


@dataclass(frozen=True)
class Access:
    caller: Caller
    reason: str = ""


def who(env: Mapping[str, str] | None = None) -> Access:
    """Classify the command before it reads the store or handles arguments."""
    env = os.environ if env is None else env
    if _QUEUE_RUN_ENV in env:
        return Access(Caller.REFUSED, "a queued job cannot use the tracker")
    stamp = env.get(TRACKER_ACCESS_ENV)
    if stamp in ("on", "true"):
        return Access(Caller.SWITCHED_ON)
    if stamp is not None or terminal.STARTED_BY_ENV in env or _LAUNCH_REQUEST_ENV in env:
        return Access(Caller.REFUSED, "this run is not switched on for the tracker")

    found = terminal.walk_moxi()
    if isinstance(found, terminal.Evidence):
        return Access(Caller.REFUSED, "the tracker's launch stamp did not reach this shell")
    if isinstance(found, terminal.Undecided):
        return Access(Caller.REFUSED, "the run could not be placed. Use a terminal of your own")
    if isinstance(found, terminal.Blocked):
        launcher = modules.announced("launcher")
        if launcher.state != modules.ABSENT and TRACKER_ACCESS_ENV not in launcher.session_env:
            return Access(Caller.REFUSED, "the process view is blocked. Update the launcher")

    return Access(Caller.PERSON if terminal.person() else Caller.PERSON_SIDE)
