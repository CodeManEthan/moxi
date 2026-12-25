"""Which session holds a comms name, and which name the calling process's session holds.

A command that needs only this shouldn't load the rest of comms, so this module imports
only what the answer takes: the claim files, the claim socket and the daemon's client.
comms offers it in memory's extension group `moxi.memory.session_names`, and
`moxi_comms.api` offers every name of `__all__` as its own.
"""

from __future__ import annotations

from . import claimfile, claimhold, paths
from .client import DaemonClient, DaemonError, DaemonOffline

#: A read's default wait for the daemon, in seconds.
READ_DEADLINE = 10.0


def session(identity: str, *, timeout_s: float = READ_DEADLINE) -> dict:
    """Which live session sits behind one bound name: the daemon's `session` answer
    (`bound`, `adapter`, `session_id`, `bound_at`, the cache read, ...). An unbound name
    answers `bound` False. Raises `DaemonOffline` or `DaemonError`."""
    client = (DaemonClient() if timeout_s is None else
              DaemonClient(timeout=timeout_s)).connect()
    try:
        answer = client.call("session", {"identity": str(identity)})
    finally:
        client.close()
    return {k: v for k, v in answer.items() if k not in ("id", "ok")}


def session_of(identity: str, *, timeout_s: float = READ_DEADLINE) -> str | None:
    """The live session id behind the bound name `identity`, as its adapter reports it;
    None when the name isn't bound (a reserved name never is) or its binding has
    reported no session id yet. Raises what `session` raises."""
    answer = session(identity, timeout_s=timeout_s)
    sid = answer.get("session_id")
    return sid if answer.get("bound") and isinstance(sid, str) and sid else None


def caller_identity(env=None) -> str | None:
    """The qualified identity the calling process's own session holds, or None.

    It is proven by the claim holder, never read from a name variable: the claim socket
    `env` names (else this process's environment) answers `claim` only to a process
    inside its session, checked on the connecting process, so an environment copied from
    another session proves nothing. None for no socket named, a path outside comms'
    runtime directory, an adapter that doesn't answer, a caller outside the session, and
    a claim that isn't bound or carries a refusal. It never returns the token, raises
    nothing for those cases, and asks the daemon nothing."""
    try:
        path = claimhold.socket_from_env(env)
    except paths.OutsideRuntime:
        return None
    if not path:
        return None
    try:
        answer = claimhold.call(path, "claim", timeout=READ_DEADLINE)
    except (claimhold.AdapterMismatch, claimhold.ClaimUnreachable):
        return None
    if (not answer.get("ok") or answer.get("state") != claimfile.BOUND
            or answer.get("line") is not None):
        return None
    qualified = (answer.get("claim") or {}).get("qualified")
    return qualified if isinstance(qualified, str) and qualified else None


__all__ = [
    # keep-sorted start
    "DaemonError",
    "DaemonOffline",
    "READ_DEADLINE",
    "caller_identity",
    "session",
    "session_of",
    # keep-sorted end
]
