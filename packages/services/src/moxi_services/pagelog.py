"""Prepare a bounded log read for the Services page."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from moxi import modules

if TYPE_CHECKING:
    from moxi.units import LogLines

#: The same sets used when reading sessions.
SETS = ("credentials", "broad")
LINE_CHARS = 500
TOO_LONG = "(a line too long to show)"


def log_value(found: LogLines, count: int,
              stamp: Callable[[float | None], str | None]) -> dict:
    """Redact the whole read before taking its last lines or clipping their text.

    A replacement that crosses line endings can move the text away from its timestamp.
    Keep the timestamps only when the number of lines still agrees.
    """
    text = "\n".join(TOO_LONG if line.too_long else line.text for line in found.lines)
    problem = found.problem
    try:
        secrets = modules.load("secrets", interface=1)
        if secrets.ok:
            text = secrets.api.redact(text, SETS)
            if problem is not None:
                problem = secrets.api.redact(problem, SETS)
        elif secrets.state != modules.ABSENT:
            return {"lines": [], "problem": None}
        lines = text.split("\n") if found.lines else []
        problem = " ".join(problem.splitlines()) if problem else None
    except Exception:  # noqa: BLE001 -- any redaction failure withholds the read
        return {"lines": [], "problem": None}
    stamps = tuple(line.at for line in found.lines) if len(lines) == len(found.lines) else (None,) * len(lines)
    return {"lines": [{"text": line[:LINE_CHARS], "at": stamp(at)}
                      for line, at in zip(lines[-count:], stamps[-count:], strict=True)],
            "problem": problem}
