"""comms' section of the connector's `startup` tool: the mail waiting for the provider's
identity, as one line a new chat in the Claude apps reads first.

The section is read from the link's pushed mail (`Link.pending()`), which is in memory:
it opens no digest, calls no daemon and marks nothing read, so `check_messages` still
returns the same mail. The line names the identity, how many messages wait, how old the
oldest is and who sent them. It holds no message text and no message id.

Every line goes through secrets' `chat_redact` before it is returned, reached through
`chat_redaction.redaction`, since secrets comes with the `connector` extra and comms
needs it nowhere else. When that can't run, the section is off with the interface's
`why`, and a line that comes back unscanned is dropped and counted.

On a host whose section is keyed (interface 6 and later), the read gets the chat's
identifier and comms reads the line of the name it picks. An identifier comms refuses
gets `NO_NAME` instead (`read_fixed`). On an older host, while `[connector] identities`
lists names, the section can't tell which name the chat chose, so it shows `NAMELESS`
(`read_fixed` again): it names no name, counts no mail and reads no link, the same line
for every chat.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from typing import Any

from ..adapters.claude_shim import parse_timestamp
from ..chat_redaction import SECRETS_INTERFACE, UNSCANNED, redaction
from ..daemon import WINDOW
from ..sending import spoken_ago

#: The section's kind and its fixed title.
KIND = "mail"
TITLE = "Mail for you"
#: An off section's why, as the connector's interface words it.
OFF_WHY = "secrets can't be checked"
#: How many senders the line names before it counts the rest.
NAMES_SHOWN = 4
#: The line while the identity's binding isn't live.
UNREACHABLE = "comms isn't reachable from the connector now."
#: The line while `[connector] identities` lists names.
NAMELESS = ("comms acts for several names here; check_messages with your Moxi identifier "
            "reads your own mail.")
#: The line for a chat whose identifier comms refuses.
NO_NAME = "This chat's Moxi identifier names no comms identity here."


def summary(link: Any, now: float) -> tuple[str, dict[str, int]]:
    """The section's line before redaction, and its counts: `waiting`, or none while the
    link isn't bound (the count is unknown then)."""
    if link is None or not link.bound:
        return UNREACHABLE, {}
    pending = link.pending()
    you = f"You are {link.identity} in comms."
    if not pending:
        return f"{you} No mail waits.", {"waiting": 0}
    count = len(pending)
    # The daemon pushes a binding at most its window of mail; more may wait behind it.
    many = f"{count} or more messages wait" if count >= WINDOW else (
        "1 message waits" if count == 1 else f"{count} messages wait")
    stamps = [s for s in (parse_timestamp(p.get("timestamp")) for p in pending)
              if s is not None]
    bits = [many]
    if stamps:
        age = _old(now - min(stamps))
        bits.append(age if count == 1 else f"the oldest {age}")
    bits.append("from " + _senders(pending))
    return f"{you} {', '.join(bits)}.", {"waiting": count}


def read(link: Any, reading: Callable[..., Any], *,
         redact: Callable[[], tuple[Callable[[str], str] | None, str | None]] = redaction,
         clock: Callable[[], float] = time.time) -> Any:
    """The section's `Reading`, built with `reading` (the interface's `Reading`)."""
    return _redacted(reading, redact, lambda: summary(link, clock()))


def read_fixed(line: str, reading: Callable[..., Any], *,
               redact: Callable[[], tuple[Callable[[str], str] | None, str | None]]
               = redaction) -> Any:
    """The section's `Reading` of one fixed line that reads no link (`NAMELESS`,
    `NO_NAME`), redacted like every line, and off when secrets can't redact."""
    return _redacted(reading, redact, lambda: (line, {}))


def _redacted(reading, redact, make) -> Any:
    chat_redact, _why = redact()
    if chat_redact is None:
        return reading(state="off", why=OFF_WHY)
    line, counts = make()
    try:
        out = chat_redact(line)
    except Exception:  # noqa: BLE001 - a set that fails now: off, as at the start
        return reading(state="off", why=OFF_WHY)
    if UNSCANNED in out:
        return reading(lines=(), counts=counts, unscanned=1)
    return reading(lines=(out,), counts=counts)


def _old(seconds: float) -> str:
    """`14 minutes old`, `2 hours old`, or `under a minute old`."""
    ago = spoken_ago(seconds)
    return "under a minute old" if ago == "just now" else ago.removesuffix(" ago") + " old"


def _senders(pending: Sequence[dict]) -> str:
    """The senders' names, oldest message first, each once: `a`, `a and b`, `a, b, c, d
    and 2 more`."""
    names: list[str] = []
    for p in pending:
        name = str((p.get("author") or {}).get("name") or "unknown")
        if name not in names:
            names.append(name)
    shown = names[:NAMES_SHOWN]
    if len(names) > NAMES_SHOWN:
        shown.append(f"{len(names) - NAMES_SHOWN} more")
    return shown[0] if len(shown) == 1 else ", ".join(shown[:-1]) + " and " + shown[-1]


__all__ = ["KIND", "NAMELESS", "NAMES_SHOWN", "NO_NAME", "OFF_WHY", "SECRETS_INTERFACE",
           "TITLE", "UNREACHABLE", "UNSCANNED", "read", "read_fixed", "redaction", "summary"]
