"""Telling the operator directly (`moxi_comms.api.tell_operator`): one copy through the
teller to comms' connector identity, then one ring of the chat only when that copy is new.

comms owns both halves, the teller (`moxi_comms.teller`) and the chat ring
(`moxi_comms.ring`), and this joins them in one order:

1. the copy: `text` told once per `key` under `module`'s send-only `name` to the
   connector identity (`[connector] identity`), with no heads-up;
2. the ring, only when the copy is new (the teller's record is not `already_told`) and
   `ring` is true: one `ring_chat(by=module, what=ring_line)`. A `too-soon` whose wait
   is at most `RING_WAIT_MAX_S` is waited out and rung once more; any other answer
   (`off`, `failed`, a longer wait) is what the call returns, not tried again.

Because the ring follows only a new copy, two callers that tell one key ring once. With
no connector identity (comms' config can't be read) nothing is sent, the ring reads
`off`, and `why` says so.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from .. import config as _config
from .. import envelope as _envelope
from .. import ring as _ring
from .. import teller as _teller

#: The longest `too-soon` wait, in seconds, that is waited out and rung once more.
RING_WAIT_MAX_S = 65.0

#: `OperatorTell.copy_state` beyond the teller's `TOLD_STATES`: the key was told before,
#: or no copy was sent because there is no connector identity.
ALREADY_TOLD, NO_COPY = "already-told", "none"

#: `OperatorTell.ring_state` beyond `ring.RINGING_STATES`: no ring was asked for, since
#: the copy was not new or the caller passed `ring=False`.
NOT_RUNG = "not-rung"

#: The wait between a `too-soon` and the ring after it; a test puts a fake clock here.
_sleep = time.sleep


@dataclass(frozen=True)
class OperatorTell:
    """What `tell_operator` did.

    `copy_state` is the copy's: the teller's state for a new key (one of `TOLD_STATES`),
    `already-told`, or `none` when no copy was sent. `ring_state` is the ring's last
    answer (one of `RINGING_STATES`), or `not-rung` when none was asked for. `told` is
    the teller's record (None with no copy), `ringing` the ring's last `Ringing` (None
    when not rung), `rings` how many rings were tried (0 to 2), `identity` the
    connector identity told (None without one) and `why` the reason, in words, when
    nothing was sent or the ring did not ring."""

    copy_state: str
    ring_state: str
    told: _teller.Told | None = None
    ringing: _ring.Ringing | None = None
    rings: int = 0
    identity: str | None = None
    why: str = ""


def _identity() -> tuple[str | None, str]:
    """comms' connector identity and, without one, why."""
    try:
        identity = _config.load().connector.identity
    except _config.ConfigError as exc:
        return None, f"comms' config can't be read, so there is no connector identity: {exc}"
    if not identity:
        return None, "no connector identity is set ([connector] identity)"
    return identity, ""


def tell_operator(module: str, name: str, key, text: str, ring_line: str, *,
                  ring: bool = True) -> OperatorTell:
    """Tell the operator `text` once per `key`, as `module` under its send-only `name`:
    a teller copy to the connector identity, then, when that copy is new and `ring` is
    true, one ring of the chat with `ring_line` (at most 120 characters on one line).

    Raises `ValueError` for a `ring_line` `ring_chat` would refuse, before anything is
    sent, and what `tell` raises before the key is recorded (`ValueError`, `OSError`,
    `moxi.files.LockTimeout`). Once the key is recorded it raises nothing."""
    if (not isinstance(ring_line, str) or len(ring_line) > _ring.WHAT_CHARS
            or _envelope.BREAK.search(ring_line)):
        raise ValueError(f"ring_line is at most {_ring.WHAT_CHARS} characters on one line")
    identity, why = _identity()
    if identity is None:
        return OperatorTell(NO_COPY, "off", ringing=_ring.Ringing("off", why=why), why=why)
    told = _teller.tell(module, name, key, identity, text)
    if told.already_told:
        return OperatorTell(ALREADY_TOLD, NOT_RUNG, told=told, identity=identity,
                            why="the key was told before, so the chat is not rung again")
    if not ring:
        return OperatorTell(told.state, NOT_RUNG, told=told, identity=identity)
    ringing = _ring.ring_chat(by=module, what=ring_line, identity=identity)
    rings = 1
    if (ringing.state == "too-soon" and ringing.wait_s is not None
            and ringing.wait_s <= RING_WAIT_MAX_S):
        _sleep(ringing.wait_s)
        ringing = _ring.ring_chat(by=module, what=ring_line, identity=identity)
        rings = 2
    why = "" if ringing.state == "rung" else (ringing.why or ringing.state)
    if ringing.state == "too-soon" and ringing.wait_s is not None:
        why = f"too soon to ring again for {ringing.wait_s:.0f} s"
    return OperatorTell(told.state, ringing.state, told=told, ringing=ringing, rings=rings,
                        identity=identity, why=why)


__all__ = ["ALREADY_TOLD", "NOT_RUNG", "NO_COPY", "RING_WAIT_MAX_S", "OperatorTell",
           "tell_operator"]
