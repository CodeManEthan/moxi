"""The Windows task stop request for the connector daemon.

Task Scheduler's `/end` kills a task without a signal. The connector's daemon declaration
therefore names `moxi-connector-stop` as its stop command. This asks the existing private
control socket to take the same stop path signals take, then waits until that socket closes
after cleanup. The core follows with `/end` as a backstop.
"""

from __future__ import annotations

import sys
import time
from collections.abc import Callable

from moxi import ipc

from . import checks
from .daemon import CUT_WAIT_S, DRAIN_S
from .providers import STOP_WAIT as PROVIDER_STOP_WAIT_S
from .server import STOP_WAIT as SERVER_STOP_WAIT_S

#: The drain, server and provider bounds, plus scheduling room.
REQUEST_STOP_WAIT_S = (DRAIN_S + CUT_WAIT_S + SERVER_STOP_WAIT_S
                       + PROVIDER_STOP_WAIT_S + 2.0)
#: How often the helper checks whether cleanup closed the control socket.
POLL_S = 0.1


def request(*, ask: Callable = checks.ask, clock: Callable[[], float] = time.monotonic,
            sleep: Callable[[float], object] = time.sleep) -> str | None:
    """Ask the running daemon to stop; None once cleanup closes its control socket."""
    try:
        answer = ask("stop")
    except ipc.IpcError as exc:
        return f"the connector could not be asked to stop: {exc}"
    if not isinstance(answer, dict) or answer.get("stopping") is not True:
        return "the connector's stop request returned an invalid answer"
    deadline = clock() + REQUEST_STOP_WAIT_S
    while clock() < deadline:
        try:
            ask("status", wait=min(checks.ASK_WAIT, max(POLL_S, deadline - clock())))
        except ipc.IpcError:
            return None
        sleep(min(POLL_S, max(0.0, deadline - clock())))
    return f"the connector still answered after {REQUEST_STOP_WAIT_S:g} s"


def main(argv: list[str] | None = None) -> int:
    """Ask the connector to stop for Task Scheduler."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args:
        print("moxi-connector-stop: takes no arguments", file=sys.stderr)
        return 2
    problem = request()
    if problem is not None:
        print(f"moxi-connector-stop: {problem}", file=sys.stderr)
        return 1
    return 0


__all__ = ["POLL_S", "REQUEST_STOP_WAIT_S", "main", "request"]
