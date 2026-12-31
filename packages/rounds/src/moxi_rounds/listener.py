"""What turns calls at a session's start: the sweep on `ready`, and the start lines on
`start` (`start_lines`).

turns imports this module in a listener thread of the session's endpoint, at the first
ask. It starts the sweep of leftover folders (`sweeping`) only when `sweep.at_start` and
`sweep.armed` are both true and the last removing run started more than
`EVERY_S` ago, as `sweep.started` says; otherwise it returns. The sweep runs in a
detached process of its own, `moxi rounds drop --leftovers --remove`, with this
process's environment less every `GIT_` variable, and the listener returns without
waiting for it. Two sessions that start together may both start one: the sweep's own
lock lets one run, and the other stops.
"""

from __future__ import annotations

import os
import time
from datetime import datetime, timezone

#: The least time between the starts of two sweeps a session's start begins.
EVERY_S = 600
#: What the detached process runs, after the path of the `moxi` command.
ARGV = ("rounds", "drop", "--leftovers", "--remove")


def ready(event) -> None:
    """Start the sweep, detached, when the settings ask for it and the last removing
    run started more than `EVERY_S` ago."""
    from moxi import config

    from . import settings as own
    from . import sweeping

    try:
        settings = own.load()
    except config.ConfigError:
        # The doctor's settings row says what is wrong; a session's start goes on.
        return None
    if not (settings["sweep.at_start"] and settings["sweep.armed"]):
        return None
    if not due(sweeping.started_file()):
        return None
    _spawn()
    return None


def start(event) -> str | None:
    """The start lines of a lead's or the queue tender's session (`start_lines`), at a
    start, resume or `/clear`; None at a compaction and for a session they don't name.
    Never raises into the session's start but the test fence's refusal. The lines' time
    is counted from this call."""
    started = time.monotonic()
    from .errors import UnfencedTest

    if getattr(event, "event", None) != "start":
        return None
    from . import start_lines

    if getattr(event, "source", None) not in start_lines.SOURCES:
        return None
    env = getattr(event, "env", None) or dict(os.environ)
    try:
        found = start_lines.lines(env, cwd=start_lines.cwd_of(event, env),
                                  started=started)
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- a session's start goes on without the lines
        import logging

        logging.getLogger("moxi.rounds.start_lines").exception("the start lines failed")
        return None
    return "\n".join(found) or None


def due(started) -> bool:
    """Whether the run whose start time the file `started` holds began more than
    `EVERY_S` ago. A file that is missing or holds no time it can read is due: the
    sweep's lock still keeps two runs apart."""
    try:
        text = started.read_text(encoding="utf-8").strip()
        at = datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (OSError, ValueError):
        return True
    age_s = time.time() - at.timestamp()
    return not 0 <= age_s < EVERY_S


def _spawn() -> int:
    import moxi.paths
    import moxi.proc

    env = {name: value for name, value in os.environ.items()
           if not name.startswith("GIT_")}
    return moxi.proc.spawn([str(moxi.paths.script("moxi")), *ARGV], env=env,
                           detached=True, output=os.devnull)


# -- the finished rounds ready to use ----------------------------------------------------

#: The launcher's stamp of a headless queue run: a job, never the operator's prompt.
QUEUE_JOB_ENV = "MOXI_LAUNCHER_QUEUE_JOB"  # noqa: MX2 -- the launcher is optional; a listener reads its stamp without importing it


def _operators(event) -> bool:
    """Whether `event` is the operator's own prompt: turns' `own`, an origin, no
    delivery, and no queue job's session."""
    env = getattr(event, "env", None) or {}
    return (getattr(event, "own", None) is True and bool(getattr(event, "origin", None))
            and getattr(event, "delivery_by", None) is None
            and not env.get(QUEUE_JOB_ENV))


def finished_prompt(event) -> str | None:
    """The hint at the operator's own prompt while finished lines wait: one line naming
    `moxi rounds finished --offer`, or None. It offers nothing and never raises into the
    prompt but the test fence's refusal."""
    if getattr(event, "event", None) != "prompt" or not _operators(event):
        return None
    from . import finished_talk
    from .errors import UnfencedTest

    try:
        return finished_talk.hint(f"run {finished_talk.OFFER} before you reply")
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- a prompt goes on without the hint
        return None


def finished_turn(event) -> None:
    """Mark told each offered line the visible reply of the operator's turn shows."""
    if getattr(event, "event", None) != "turn" or getattr(event, "own", None) is not True:
        return None
    text = getattr(event, "reply_text", None)
    if not text:
        # No visible text: the two-handoff bound settles the lines.
        return None
    from . import finished_talk
    from .errors import UnfencedTest

    try:
        finished_talk.seen(text, finished_talk.TURNS)
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- an unwritten receipt leaves the bound to settle it
        import logging

        logging.getLogger("moxi.rounds.finished").exception("the reply's receipt failed")
    return None


def wants_reply_text(env) -> bool:
    """The turn row's `reply_text` option: the visible text while offers are on."""
    from . import finished_talk
    from . import settings as own
    from .errors import UnfencedTest

    try:
        return finished_talk.offers_on(own.load())
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- settings that don't read ask for nothing
        return False


__all__ = ["ARGV", "EVERY_S", "QUEUE_JOB_ENV", "due", "finished_prompt", "finished_turn",
           "ready", "start", "wants_reply_text"]
