"""The update request one long-lived turns process owes its main agent."""

from __future__ import annotations

import time
from collections.abc import Mapping

OLD_CODE_LINE_ENV = "MOXI_TURNS_OLD_CODE_LINE"
SECOND_REQUEST_AFTER_S = 2 * 60 * 60


def _line(env: Mapping[str, str], harness_pid: int) -> str | None:
    line = env.get(OLD_CODE_LINE_ENV)
    if not line:
        return None
    try:
        from moxi import terminal

        run = terminal.Run(harness_pid, "", "", None)
        if terminal.agent(run=run) is not None:
            return None
    except Exception:  # noqa: BLE001 -- an unreadable process tree does not lose the line
        pass
    return line


class Request:
    """One process's line, given at most twice after its held code reads old."""

    def __init__(self, env: Mapping[str, str], *, harness_pid: int):
        self.line = _line(env, harness_pid)
        self.old = False
        self.loaned = False
        self.given = 0
        self.asked: list[float] = []

    def refresh(self, reading: Mapping, *, now: float | None = None) -> bool:
        """Keep whether the code is old; return whether the floor's presence changed."""
        before = self.waiting(now=now)
        if reading.get("state") == "old":
            self.old = True
        return before != self.waiting(now=now)

    def waiting(self, *, now: float | None = None) -> bool:
        if self.line is None or not self.old or self.loaned or self.given >= 2:
            return False
        if self.given == 0:
            return True
        at = time.time() if now is None else now
        return bool(self.asked) and at - self.asked[0] >= SECOND_REQUEST_AFTER_S

    def take(self, *, now: float | None = None) -> str | None:
        """Loan the due line to one answer, without counting it as given yet."""
        if not self.waiting(now=now):
            return None
        self.loaned = True
        return self.line

    def accept(self, *, now: float | None = None) -> None:
        """Count the loan as given once the process knows the answer went out."""
        if not self.loaned:
            return
        self.loaned = False
        self.given += 1
        self.asked.append(time.time() if now is None else now)

    def restore(self) -> None:
        """Put a cancelled, abandoned, failed or otherwise lost answer's loan back."""
        self.loaned = False


__all__ = ["OLD_CODE_LINE_ENV"]
