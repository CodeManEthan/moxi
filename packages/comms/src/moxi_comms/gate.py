"""comms' gate on the operator's own acts: who may mint the connector's sign-in codes, and
who may set or remove a wake route (`moxi comms wake`).

The provider declares these checks as its mint gate (`connector/gate.py`), and the wake
verbs run them on their own process; it is here, outside the provider package, so the CLI
reaches it without loading the connector.

The connector mints a sign-in code only when a loaded provider declares a gate and no gate
refuses. comms' gate has two checks, each answering a refusal text or None:

* `peer(peer)` runs on the control socket's peer before every mint. It is the walk the
  daemon makes before a send under a reserved name: the peer's pid, walked up its
  ancestry against every live claim's roots, strictly. A peer inside a session is
  refused, and so is a peer the walk can't place (a process gone, an ancestry that can't
  be read), never read as outside. This check is the gate.
* `moxi comms wake set` and `wake remove` run both checks on their own process, with
  refusals that name their own verb.
* `shell(env)` runs in `moxi connector code` before it asks the socket: the shell must be
  the operator's lane, as `moxi comms cache` tells it. No claim socket and no session
  name, and `MOXI_COMMS_OPERATOR` set. It gives an honest refusal early; a process can
  call the socket directly, so it is not a gate.

What the gate does not stop, plainly: a process of this user outside every session's
process tree (one an agent started with `setsid` or `systemd-run --user`, a timer, a
harness comms doesn't know) passes the walk. That is the boundary comms already keeps for
the operator's lane and for reserved names; `docs/security.md` says so.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping

from . import claimfile, claimhold, membership
from .constants import NAME_ENV
from .sender import OPERATOR_ENV, OperatorRefused, operator_from_env

log = logging.getLogger("comms.gate")

#: The verb each refusal names by default: the mint's.
MINT_VERB = "moxi connector code"
#: The socket's refusal: the peer is inside a session, or the walk couldn't tell. `{verb}`
#: is the verb to run in the operator's own terminal.
PEER_REFUSED_FOR = ("This process is inside an agent session, or {by} couldn't tell "
                    "whether it is. Run {verb} in your own terminal.")
PEER_REFUSED = PEER_REFUSED_FOR.format(by="the connector", verb=MINT_VERB)
#: The verb's refusal of a shell inside a session. `{name}` is the session's name.
SHELL_IN_SESSION_FOR = ("This shell is inside the agent session {name} (MOXI_COMMS_NAME or a "
                        "claim socket is set). Run {verb} in your own terminal, "
                        "outside every agent session.")
SHELL_IN_SESSION = SHELL_IN_SESSION_FOR.replace("{verb}", MINT_VERB)
#: The verb's refusal of a shell with no operator stamp.
SHELL_NO_OPERATOR = (f"This shell carries no operator stamp: {OPERATOR_ENV} is not set. "
                     "Your own terminal sets it; comms' configuration doc says how.")

def peer(peer, *, view: membership.ProcView | None = None, records=None,
         alive: Callable | None = None, refusal: str = PEER_REFUSED,
         what: str = "a sign-in code") -> str | None:
    """The socket's check of one control-socket `Peer` (its `pid` and `proc`, a
    `moxi.proc.ProcId`). None lets the mint through; anything else refuses it. The wake
    verbs run the same walk on their own process, with their own `refusal` and `what`
    (the act the log names).

    `view`, `records` (the live claim records, `(key, record)` pairs) and `alive` (a
    `ProcId`'s liveness) are the process table's readers, for a test; each defaults to
    what the daemon's own walk reads."""
    pid = getattr(peer, "pid", None)
    ident = getattr(peer, "proc", None)
    if not pid or ident is None:
        return refusal
    if alive is None:
        from moxi import proc as moxi_proc

        alive = moxi_proc.alive
    try:
        if not alive(ident):
            return refusal
        view = view or membership.DEFAULT_PROC
        live = claimfile.live_records(view) if records is None else list(records)
        inside = membership.sessions_of(pid, claimfile.membership_table(live), view,
                                        strict=True)
    except membership.Unplaceable as exc:
        log.info("%s was refused: process %s's ancestry stops at %s, which can't be read",
                 what, pid, exc.pid)
        return refusal
    except Exception:  # noqa: BLE001 - a walk that fails never reads as outside
        log.exception("%s was refused: process %s couldn't be placed", what, pid)
        return refusal
    if inside:
        log.info("%s was refused: process %s is inside a session", what, pid)
        return refusal
    return None


def shell(env: Mapping[str, str], *, overlay: Callable | None = None,
          verb: str = MINT_VERB) -> str | None:
    """The verb's check of its own environment `env`. None when it is the operator's
    lane; else the refusal naming the check that failed and `verb`, the verb to run in
    the operator's own terminal. `overlay` reads the shell's claim socket
    (`claimhold.claim_overlay`), for a test."""
    env = dict(env)
    seen = (overlay or claimhold.claim_overlay)(env)
    if env.get(claimhold.CLAIM_SOCKET_ENV) or env.get(NAME_ENV) or seen.get(NAME_ENV):
        return SHELL_IN_SESSION_FOR.format(name=_session_name(env, seen), verb=verb)
    try:
        operator = operator_from_env(seen)
    except OperatorRefused:
        return SHELL_IN_SESSION_FOR.format(name=_session_name(env, seen), verb=verb)
    if operator is None:
        return SHELL_NO_OPERATOR
    return None


def _session_name(env: Mapping[str, str], seen: Mapping[str, str]) -> str:
    """The session's name as the shell's claim socket answers it, else as its stamp
    spells it, else a placeholder that says the claim socket names it."""
    name = (seen.get(NAME_ENV) or env.get(NAME_ENV) or "").strip()
    return name or "that holds this shell's claim socket"


__all__ = ["MINT_VERB", "PEER_REFUSED", "PEER_REFUSED_FOR", "SHELL_IN_SESSION",
           "SHELL_IN_SESSION_FOR", "SHELL_NO_OPERATOR", "peer", "shell"]
