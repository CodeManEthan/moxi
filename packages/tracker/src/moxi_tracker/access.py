"""Place a tracker command by its own stamps and the processes above it."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum

from moxi import modules, terminal
from moxi.paths import UnfencedTest

TRACKER_ACCESS_ENV = "MOXI_TRACKER_ACCESS"

# A launch can use a different Moxi installation than the command it starts.
_COMMS_NAME_ENV = "MOXI_COMMS_NAME"  # noqa: MX2 -- read the external stamp without comms
_LAUNCH_REQUEST_ENV = "MOXI_LAUNCHER_REQUEST"  # noqa: MX2 -- recognize launches without launcher
_QUEUE_RUN_ENV = "MOXI_LAUNCHER_QUEUE_RUN"  # noqa: MX2 -- refuse queued jobs without launcher

class Caller(Enum):
    SWITCHED_ON = 1
    REFUSED = 2
    PERSON_SIDE = 3
    PERSON = 4


@dataclass(frozen=True)
class Access:
    caller: Caller
    reason: str = ""


def switched_on(env: Mapping[str, str]) -> bool:
    """Whether `env` is a launch switched on for the tracker: the launcher's stamp on, in
    a run that is no job of the launcher's queue. Reads `env` alone."""
    return _QUEUE_RUN_ENV not in env and env.get(TRACKER_ACCESS_ENV) in ("on", "true")


def who(env: Mapping[str, str] | None = None) -> Access:
    """Classify the command before it reads the store or handles arguments."""
    run_env = os.environ if env is None else env
    # Read launch stamps even if the launcher that set them is in another installation.
    if _QUEUE_RUN_ENV in run_env:
        return Access(Caller.REFUSED, "a queued job cannot use the tracker")
    stamp = run_env.get(TRACKER_ACCESS_ENV)
    if switched_on(run_env):
        return Access(Caller.SWITCHED_ON)
    # The core marks its own children. Only the stamp this process started with
    # tells us whether Moxi started the process itself.
    started_by = (terminal.Run.here({}).started_by if env is None
                  else env.get(terminal.STARTED_BY_ENV))
    if stamp is not None or started_by is not None or _LAUNCH_REQUEST_ENV in run_env:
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


def sender(caller: Caller) -> str:
    """Keep the launch's name with a report, or identify its launch if no name is known."""
    if caller is not Caller.SWITCHED_ON:
        return "by hand"
    request = os.environ.get(_LAUNCH_REQUEST_ENV, "")
    if request:
        try:
            launcher = modules.load("launcher", interface=2)
            if launcher.ok:
                for launch in launcher.api.running(live_only=False):
                    if launch.request_id == request and launch.has_recorded_name:
                        return launch.name
        except UnfencedTest:
            raise
        except Exception:  # noqa: BLE001 -- an unavailable launch log supplies no name
            pass
    return os.environ.get(_COMMS_NAME_ENV, "").strip() or (
        f"launch {request}" if request else "unnamed agent")
