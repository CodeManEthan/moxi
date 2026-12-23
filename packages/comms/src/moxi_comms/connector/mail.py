"""comms' section of the connector's `startup` tool: the mail waiting for the provider's
identity, as one or two lines a new chat in the Claude apps reads first.

The section is read from the daemon's `unread` read of the identity's binding
(`Link.unread`), brief, in at most two calls bounded together by `READ_WAIT_S`: it opens
no digest, releases nothing held back and marks nothing read, so `check_messages` still
returns the same mail. The first line names the identity, how many of its unread
messages wait (each once, those held back or in an open digest too), how old the oldest
is and who sent them; a second, only while front mail waits, counts it by kind. Neither
holds message text or a message id. With a daemon that has no `unread`, the line is read
from the pushed mail the link holds in memory (`Link.pending()`), as many as the
daemon's window; when a read fails, from that pushed mail again, counted as `N or more`.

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

On a host offering interface 11, the read gets the sign-in's identity as well. A sign-in
that names one reads that name's line, whatever its identifier, or `NOT_OURS` for an
identity that isn't one of comms' names; one that names none reads as above.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Sequence
from typing import Any

from ..adapters.claude_shim import parse_timestamp
from ..chat_redaction import SECRETS_INTERFACE, UNSCANNED, redaction
from ..daemon import WINDOW
from ..sending import spoken_ago
from .tools import front_words

log = logging.getLogger("comms.connector.mail")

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
#: The line for a sign-in whose identity isn't one of comms' names.
NOT_OURS = "This sign-in's identity isn't one of comms' names here."
#: What follows the identity when the mail couldn't be counted and none was pushed.
UNCOUNTED = "Your mail couldn't be counted now; check_messages reads it."
#: Seconds the section's two reads of the daemon may take together.
READ_WAIT_S = 1.0


def summary(link: Any, now: float, *,
            timer: Callable[[], float] = time.monotonic) -> tuple[tuple[str, ...],
                                                                 dict[str, int]]:
    """The section's lines before redaction, and their counts: `waiting` and `front` from
    the daemon's `unread`, `waiting` alone from the pushed mail, and none while the link
    isn't bound or no mail could be counted. `timer` measures `READ_WAIT_S`."""
    if link is None or not link.bound:
        return (UNREACHABLE,), {}
    you = f"You are {link.identity} in comms."
    started = timer()
    try:
        if not getattr(link, "has_unread", False):
            return _pushed(link, you, now, unsure=False)
        first = link.unread({"front": "only", "brief": True}, timeout=READ_WAIT_S)
        total = int(first.get("total") or 0)
        front_total = int(first.get("front_total") or 0)
        oldest = parse_timestamp(first.get("oldest_at"))
        front = list(first.get("messages") or ())
    except Exception as exc:  # noqa: BLE001 - the section never raises; the line says less
        _failed(link, "counted", exc)
        if not link.bound:
            return (UNREACHABLE,), {}
        return _pushed(link, you, now, unsure=True)
    counts = {"waiting": total, "front": front_total}
    if not total:
        return (f"{you} No mail waits.",), counts
    bits = ["1 message waits" if total == 1 else f"{total} messages wait"]
    if oldest is not None:
        age = _old(now - oldest)
        bits.append(age if total == 1 else f"the oldest {age}")
    listed = _listed(link, READ_WAIT_S - (timer() - started))
    if listed:
        # `unread` lists only mail handed to the binding; `total` also counts what is
        # held back or in an open digest.
        bits.append(("from " if len(listed) >= total else "some of them from ")
                    + _senders(listed))
    lines = [f"{you} {', '.join(bits)}."]
    if front_total:
        words = front_words(front_total, sum(m.get("kind") == "reply" for m in front),
                            sum(m.get("kind") == "urgent" for m in front))
        lines.append(f"First on your next send or check_messages: {words}.")
    return tuple(lines), counts


def _pushed(link: Any, you: str, now: float, *,
            unsure: bool) -> tuple[tuple[str, ...], dict[str, int]]:
    """The line from the link's pushed mail: as many as the daemon's window, and, when
    `unsure` (a read failed), only as many as were pushed, `N or more`."""
    pending = link.pending()
    if not pending:
        return ((f"{you} {UNCOUNTED}",), {}) if unsure else (
            (f"{you} No mail waits.",), {"waiting": 0})
    count = len(pending)
    # The daemon pushes a binding at most its window of mail; more may wait behind it.
    many = f"{count} or more messages wait" if unsure or count >= WINDOW else (
        "1 message waits" if count == 1 else f"{count} messages wait")
    stamps = [s for s in (parse_timestamp(p.get("timestamp")) for p in pending)
              if s is not None]
    bits = [many]
    if stamps:
        age = _old(now - min(stamps))
        bits.append(age if many == "1 message waits" else f"the oldest {age}")
    bits.append("from " + _senders(pending))
    return (f"{you} {', '.join(bits)}.",), {"waiting": count}


def _listed(link: Any, left: float) -> list[dict]:
    """The handed mail, brief, oldest first, for the senders' names: read in the `left`
    seconds of `READ_WAIT_S`, and empty when none is left or the read fails."""
    if left <= 0:
        log.warning("%s's mail couldn't be named by sender for the startup section: no "
                    "time left", link.identity)
        return []
    try:
        return list(link.unread({"order": "oldest", "brief": True}, timeout=left)
                    .get("messages") or ())
    except Exception as exc:  # noqa: BLE001 - the line goes without its senders
        _failed(link, "named by sender", exc)
        return []


def _failed(link: Any, what: str, exc: BaseException) -> None:
    """One log line for a read that failed: the identity and the error, no mail."""
    log.warning("%s's mail couldn't be %s for the startup section: %s: %s",
                link.identity, what, type(exc).__name__, " ".join(str(exc).split()))


def read(link: Any, reading: Callable[..., Any], *,
         redact: Callable[[], tuple[Callable[[str], str] | None, str | None]] = redaction,
         clock: Callable[[], float] = time.time,
         timer: Callable[[], float] = time.monotonic) -> Any:
    """The section's `Reading`, built with `reading` (the interface's `Reading`)."""
    return _redacted(reading, redact, lambda: summary(link, clock(), timer=timer))


def read_fixed(line: str, reading: Callable[..., Any], *,
               redact: Callable[[], tuple[Callable[[str], str] | None, str | None]]
               = redaction) -> Any:
    """The section's `Reading` of one fixed line that reads no link (`NAMELESS`,
    `NO_NAME`), redacted like every line, and off when secrets can't redact."""
    return _redacted(reading, redact, lambda: ((line,), {}))


def _redacted(reading, redact, make) -> Any:
    chat_redact, _why = redact()
    if chat_redact is None:
        return reading(state="off", why=OFF_WHY)
    lines, counts = make()
    try:
        out = [chat_redact(line) for line in lines]
    except Exception:  # noqa: BLE001 - a set that fails now: off, as at the start
        return reading(state="off", why=OFF_WHY)
    shown = tuple(line for line in out if UNSCANNED not in line)
    if len(shown) < len(out):
        return reading(lines=shown, counts=counts, unscanned=len(out) - len(shown))
    return reading(lines=shown, counts=counts)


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


__all__ = ["KIND", "NAMELESS", "NAMES_SHOWN", "NO_NAME", "OFF_WHY", "READ_WAIT_S",
           "SECRETS_INTERFACE", "TITLE", "UNCOUNTED", "UNREACHABLE", "UNSCANNED", "read",
           "read_fixed", "redaction", "summary"]
