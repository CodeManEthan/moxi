"""`Ringing`, what the ring's `ring_chat` answers (`connector/ring.py`). It lives apart
from the ring, which only the connector's host loads, so a caller outside the connector
package can name the answer."""

from __future__ import annotations

from dataclasses import dataclass

#: What a `Ringing`'s `state` may be.
STATES = ("rung", "too-soon", "off", "failed")


@dataclass(frozen=True)
class Ringing:
    """What `ring_chat` did: `state` is `rung`; `too-soon`, with `wait_s`, the seconds
    until the clock allows a ring or an open attempt comes of age; `off`, with `why`
    (ringing is off, no address is recorded, or it is stale); or `failed`, with `why`
    (no claude command, a command that couldn't start, or a ring refused or of unknown
    outcome)."""

    state: str
    wait_s: float | None = None
    why: str | None = None


__all__ = ["STATES", "Ringing"]
