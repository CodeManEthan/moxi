"""What a self relaunch knows of old Moxi code: its session's, as turns' `session` answer
gives it (`code`), and its waiting job's own (`moxi.code`).

    session_code(session)    # the session's `code`, or None: not read, or not given
    unsettled(answer)        # an `unknown` that only means an update is being settled
    Own.make()               # the job's own held code, made as a self run's job starts

A session's turns process says in its `session` answer whether it holds Moxi code older
than the installed copy: `{state, packages, since, why, ...}`, `state` `current`, `old`
or `unknown`. A turns from before that answer sends no `code`, and a read that fails says
nothing either. Old is final for a process.

An `unknown` is unsettled while an update is being written or compared: `moxi.code` never
waits for its comparison, so the first answer after an update is `unknown` with one of
`UNSETTLED_WHYS`. That one means "not yet known", never "not old"; an `unknown` for any
other reason (an editable install, records that can't be read) is no answer to wait for.

A session read old waits longer (`person_s`, `wait_s`): its person window is
`OLD_PERSON_S` and its wait for quiet `OLD_WAIT_S`, unless the setting is longer.

The job's own held code (`Own`) is made only by a self relaunch's waiting job
(`job.run`), never by a plain `moxi` command or by any other job kind: making a
`moxi.code.Held` adds its import finder to the process. A core without `moxi.code`, or a
`Held` that raises, leaves the job with no look, as one that never looked.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

log = logging.getLogger("moxi.launcher.oldcode")

#: The states of a `code` answer.
CURRENT, OLD, UNKNOWN = "current", "old", "unknown"
#: The words `moxi.code` gives as an `unknown`'s `why` while an update is being written
#: or compared: the answers that are not yet known.
UNSETTLED_WHYS = ("a Moxi update is being compared",
                  "a Moxi update may still be being written")
#: How long a person's turn, or a client's activity, holds an old session's relaunch, and
#: how long its run waits for quiet, in seconds; a longer setting wins.
OLD_PERSON_S = 600.0
OLD_WAIT_S = 3600.0
#: The run event a self run writes once, when it read its session's code old.
OLD_CODE = "old-code"
#: The hold, and the word of a run that ended on it, while an update is being written or
#: compared under the session or under the job.
CODE_UNSETTLED = "code-unsettled"
#: The word of a run that ended because its job holds old code itself.
JOB_OLD = "job-old"


def session_code(session: Any) -> Mapping[str, Any] | None:
    """The `code` in the session's `session` answer, asked now (turns' `Session.refresh`);
    None when the read fails or the answer carries none. Never raises."""
    try:
        info = session.refresh()
    except Exception as exc:  # noqa: BLE001  (a read that fails says nothing)
        log.debug("the session answer could not be read: %s", exc)
        return None
    found = info.get("code") if isinstance(info, Mapping) else None
    return found if isinstance(found, Mapping) else None


def is_old(answer: Mapping[str, Any] | None) -> bool:
    """Whether a `code` answer says `old`."""
    return answer is not None and answer.get("state") == OLD


def unsettled(answer: Mapping[str, Any] | None) -> bool:
    """Whether a `code` answer is the `unknown` of an update being written or compared
    (`UNSETTLED_WHYS`), which a later look settles."""
    return (answer is not None and answer.get("state") == UNKNOWN
            and answer.get("why") in UNSETTLED_WHYS)


def old_detail(answer: Mapping[str, Any]) -> dict[str, Any]:
    """What a run records of an old answer: the changed `packages` and `since`."""
    packages = answer.get("packages")
    since = answer.get("since")
    return {"packages": [str(name) for name in packages]
            if isinstance(packages, (list, tuple)) else [],
            "since": since if isinstance(since, (int, float))
            and not isinstance(since, bool) else None}


def person_s(setting_s: float, *, old: bool) -> float:
    """The person window of a run: `relaunch.person_s`, or for an old session at least
    `OLD_PERSON_S`."""
    return max(setting_s, OLD_PERSON_S) if old else setting_s


def wait_s(setting_s: float, *, old: bool) -> float:
    """How long a self run waits for quiet: `relaunch.wait_s`, or for an old session at
    least `OLD_WAIT_S`."""
    return max(setting_s, OLD_WAIT_S) if old else setting_s


class Own:
    """The waiting job's own held code: a `moxi.code.Held` made as the job starts, or
    None when the core has none or making it failed."""

    def __init__(self, held: Any | None):
        self.held = held

    @classmethod
    def make(cls) -> Own:
        """Make the job's `Held`. Never raises."""
        try:
            from moxi import code
        except ImportError as exc:
            log.info("the core has no held-code test: %s", exc)
            return cls(None)
        try:
            return cls(code.Held())
        except Exception as exc:  # noqa: BLE001  (no look is as today)
            log.warning("the job's held code could not be read: %s", exc)
            return cls(None)

    def look(self) -> Mapping[str, Any] | None:
        """`moxi.code.look` of the job's `Held`, or None with none. Never waits, never
        raises."""
        if self.held is None:
            return None
        try:
            from moxi import code

            return code.look(self.held)
        except Exception as exc:  # noqa: BLE001  (a look that fails is no answer)
            log.warning("the job's held code could not be looked at: %s", exc)
            return None


__all__ = [
    # keep-sorted start
    "CODE_UNSETTLED",
    "CURRENT",
    "JOB_OLD",
    "OLD",
    "OLD_CODE",
    "OLD_PERSON_S",
    "OLD_WAIT_S",
    "Own",
    "UNKNOWN",
    "UNSETTLED_WHYS",
    "is_old",
    "old_detail",
    "person_s",
    "session_code",
    "unsettled",
    "wait_s",
    # keep-sorted end
]
