"""The daemon steps the Claude shim and the harness adapters share: the register, the
registration of the session's tool token, the `owed` query, and what the launch has in
hand (`InHand`).

One register is: arm `replaying`, open a `DaemonClient`, register, and, when the
answer came back on a connection that is still open and the owner has not stopped,
install the binding under the owner's lock. Each caller keeps its own register fields
(the `register` callable) and its own way of saying the bind was declined: the shim
returns False, the harness raises `DroppedAfterAnswer`.

The owner is read for `_lock`, `_stop`, `socket_path` and `_on_push`, and written for
`replaying`, `identity`, `tier`, `offline` and its claim holder (`claims`).

**The tool token.** A session launched with comms' tools carries its token in
`MOXI_COMMS_MCP_TOKEN`. The adapter reads it once (`ToolToken.from_env`), keeps its
hash and drops the value. After every bind that took hold, the first and each rebind,
the hash is registered on the connection that holds the binding (`mcp_token`), so the
daemon maps the token to this binding again after a dropped connection or a daemon
restart. The first bind runs before the adapter gives its wrapper the ready word, so the
harness, and its first connect to comms' tools, normally start after the registration.
"""

from __future__ import annotations

import logging
import os
import time
from time import monotonic

from .. import constants, wire
from ..claimhold import is_given_refusal
from ..client import DaemonError, DaemonOffline

log = logging.getLogger("comms.binding")

#: Why `register_and_install` declined a bind the daemon answered.
STOPPED = "stopped"         # the owner's `stop()` came while the register was in flight
DROPPED = "dropped"         # the connection closed after the answer, before the install


OWN_CLAIM_STILL_HELD = ("comms offline for the rest of this session: the name is still "
                        "held under its own claim key by an adapter of this session. "
                        "No longer retrying.")
OWN_CLAIM_RETRY_S = 120.0
RETRY_OWN_CLAIM = "retry"
OWN_CLAIM_EXPIRED = "expired"


class OwnClaimRetry:
    """Track a supervisor's run of refusals from its own claim's binding."""

    def __init__(self):
        self.deadline: float | None = None

    def reset(self) -> None:
        self.deadline = None

    def on_refused(self, exc: DaemonError, *, ever_held: bool) -> str | None:
        if not is_given_refusal(exc):
            return None
        holder = exc.data.get("holder") or {}
        if not (ever_held and exc.code == wire.NAME_HELD and holder.get("same_claim") is True):
            self.reset()
            return None
        now = monotonic()
        if self.deadline is None:
            self.deadline = now + OWN_CLAIM_RETRY_S
        return RETRY_OWN_CLAIM if now < self.deadline else OWN_CLAIM_EXPIRED


class ToolToken:
    """This session's token for comms' tools, kept as its hash only.

    `register(client)` registers the hash for the binding `client` holds and answers
    whether the daemon serves the tools now. The daemon's `mcp-token-taken` and
    `mcp-token-revoked` are final for the launch: said once, and nothing is registered
    again (a relaunch mints a new token). A refusal the daemon marks "try again" is tried
    again at once, up to `TRIES` in all; any other failure waits for the next bind."""

    #: How many times one bind's registration is tried when the daemon says try again.
    TRIES = 3
    #: The pause between those tries, in seconds.
    PAUSE = 0.2

    def __init__(self, token_hash: str):
        self.hash = token_hash
        #: The daemon's final refusal (its code name), once given.
        self.refused: str | None = None
        #: What the last registration the daemon answered said of `served`.
        self.served: bool | None = None

    def __repr__(self) -> str:
        return f"ToolToken(refused={self.refused!r}, served={self.served!r})"

    @classmethod
    def from_env(cls, source_env=None) -> "ToolToken | None":
        """The token of a launch whose environment carries comms' entry (the stamped
        token and URL, both non-empty), or None. The value is taken out of `environ`
        (the process's own by default): only its hash stays."""
        from ..mcp import tokens
        from ..mcp.additions import TOKEN_ENV, carries

        env = os.environ if source_env is None else source_env
        if not carries(env):
            return None
        return cls(tokens.digest(env.pop(TOKEN_ENV)))

    def register(self, client) -> bool | None:
        """`mcp_token` on `client`, the connection that holds the binding. True or False
        is the daemon's `served`; None when nothing was registered: a daemon whose hello
        doesn't list `mcp`, a final refusal now or before, or a failure the next bind
        tries again."""
        if self.refused is not None:
            return None
        if "mcp" not in (getattr(client, "capabilities", None) or ()):
            return None
        for attempt in range(1, self.TRIES + 1):
            try:
                answer = client.mcp_token(self.hash)
            except DaemonError as exc:
                if exc.code in (wire.MCP_TOKEN_TAKEN, wire.MCP_TOKEN_REVOKED):
                    self.refused = wire.CODE_NAMES[exc.code]
                    log.warning("comms' tools are off for this session: the daemon "
                                "refused its token (%s: %s); a relaunch gets a new one",
                                self.refused, exc)
                    return None
                if exc.try_again and attempt < self.TRIES:
                    time.sleep(self.PAUSE)
                    continue
                log.warning("this session's tool token was not registered (%s); the "
                            "next bind registers it", exc)
                return None
            except DaemonOffline as exc:
                log.info("this session's tool token was not registered (%s); the next "
                         "bind registers it", exc)
                return None
            self.served = bool((answer or {}).get("served"))
            return self.served
        return None                                          # pragma: no cover


def register_and_install(owner, *, client_type, on_close, register, install, ledger,
                         accept=None, bound=None, disarm: bool = True, token=None,
                         registered=None):
    """Register once, and install the binding unless it must be declined.

    `client_type` builds the connection (the caller's module's `DaemonClient`, read at
    call time). `on_close` is the connection's close handler. `register(client)` sends
    the caller's `bind` and returns the answer. `accept(answer)`, when given,
    runs before anything is installed and may raise to refuse the answer. Any failure
    from connect to `accept` closes the connection and is raised again.

    Under the owner's lock, a bind is declined when `stop()` has been called (STOPPED)
    or when the connection has already closed (DROPPED); the connection is closed and
    the reason returned. A refusal the daemon gave (`claimhold.is_given_refusal`) is
    noted in the owner's claim holder before it is raised again. Otherwise
    `install(client, answer)` takes the client (the owner's own attribute for it, and
    whatever else it keeps from the answer), the reply `ledger` takes the first
    registration's `high`, the claim holder is told it is bound, and `identity`, `tier`
    and `offline` are set. Returns the answer.

    `bound(answer)`, when given, runs right after the claim holder is told it is bound and
    before `identity` changes, so it sees the old name, and it never runs when that write
    raises. A caller whose bookkeeping must wait for a bind that took hold uses it.

    `disarm` sets `replaying` back to False on a failure or a declined bind; a caller
    that passes False leaves it armed until its next register arms it again.

    `token` (a `ToolToken`), when given, is registered on the new connection once the
    binding is installed, outside the owner's lock (its answer comes on the reader
    thread, which takes that lock). `registered(served)` is then told the daemon's
    answer, when there was one.

    A failure after the install (the claim file's write, `bound`) closes the connection
    and is raised again: nothing is left holding the name with no way to close it.
    """
    with owner._lock:
        # Armed BEFORE the register round trip: `replay_complete` can land on the
        # reader thread before `register` returns, and a late flag would strand it.
        owner.replaying = True
    client = client_type(owner.socket_path, on_push=owner._on_push, on_close=on_close)
    try:
        client.connect()
        resp = register(client)
        if accept is not None:
            accept(resp)
    except BaseException as exc:
        client.close()              # a refused claim never leaves a connection behind
        if is_given_refusal(exc):
            # The claim holder keeps the daemon's words, which `mail` answers.
            owner.claims.note_refusal(str(exc))
        if disarm:
            with owner._lock:
                # Nothing landed, so nothing is replaying. A launch into a down daemon
                # would otherwise leave `replaying` True for the life of the session.
                owner.replaying = False
        raise
    with owner._lock:
        if owner._stop.is_set():
            # A bind must not outlive `stop()`. A session that ends while the daemon is
            # down has a supervisor running, and one already inside `register` would
            # otherwise hand the owner a live binding with nothing left to close it: the
            # daemon would hold it until the process exits, and the claim holder would
            # write back the claim file `stop()` removed. Closing here releases it now.
            client.close()
            if disarm:
                owner.replaying = False
            return STOPPED
        if not client.connected:
            # The daemon answered `register` and the connection closed before this
            # thread got here. The close handler runs on the reader thread and has
            # already run (the reader marks the client closed before calling it): it saw
            # `offline` still True, so it said nothing and will never run again for this
            # client. Taking the binding now would leave `offline` False over a dead
            # client, and the supervisor, which registers only while `offline` is True,
            # would never register again.
            #
            # Under the owner's lock, which the close handler takes too, the ordering is
            # total: the close landed first and this declines, or the handler runs after
            # the install below and reads the binding offline.
            client.close()
            if disarm:
                owner.replaying = False
            return DROPPED
        install(client, resp)
        try:
            if ledger.hwm is None and resp.get("high") is not None:
                # The first registration's catch-up boundary: a `re:` at or below it
                # was sent before this process could see payments.
                ledger.hwm = str(resp["high"])
            owner.claims.bound(resp)
            if bound is not None:
                bound(resp)
        except BaseException:
            # The binding is installed on a connection the owner now holds, but the
            # bind did not take hold here. Left open, that connection would keep the
            # name bound, and the next register would replace the owner's reference to
            # it, leaving nothing able to close it. Closing it releases the name; the
            # close handler sees `offline` still True and says nothing.
            client.close()
            if disarm:
                owner.replaying = False
            raise
        owner.identity = resp["identity"]["qualified"]
        owner.tier = resp["identity"]["tier"]
        owner.offline = False
    if token is not None:
        served = token.register(client)
        if served is not None and registered is not None:
            registered(served=served)
    return resp


#: How long the step that reopens copies and repeats refused reports waits after a try
#: the daemon refused or didn't answer, as a batch that goes back waits
#: (`harness.FLUSH_RETRY`).
REOPEN_RETRY_S = 1.0

#: What `InHand.status` answers for an id put in the session and not settled.
HELD = "held"
#: For an id whose turn ended with an answer that no ack of this binding has taken.
ANSWERED = "answered"
#: What `InHand.reopened` answers when a bind came since the step read its binding.
STALE = "stale"
#: For an id the daemon left out of the copy's digest (withdrawn, expired or gone).
GONE = "gone"
#: For a copy whose turn failed meanwhile: it goes into the queue as new mail.
NEW = "new"


class InHand:
    """What this launch has put in its session, by message id, kept in memory across
    binds. A message handed to a session belongs to the launch, not to its connection:
    when the daemon hands its row again after a restart or a dropped connection, the
    adapter takes the row into a digest of the new binding instead of passing the message
    on again. Nothing is written to disk, so an adapter that ended repeats what it had.

    `held` maps each id put in the session to the digest it was handed under, which
    stays its hand's name, from the `open_digest` answer (taken only when no bind came
    since the batch left the queue) until its turn ends, or its hand-in fails or raises.
    `answered` holds the ids whose turn ended with an answer, until a `turn_ended` that
    names their digest goes through on that digest's own binding. `digest` is each such
    id's digest on this binding, and `copies` the payloads the daemon handed again for
    ids held or answered with no digest on this binding. A bind clears `digest` and
    `copies`, never `held` or `answered`, and counts itself in `binds`: an answer read
    under an earlier count does not count.

    `injected_high` is the highest id reported `injected` on this binding, and
    `copy_injected` the (id, digest) of the copy whose text-less `injected` set it, if
    one did. `due` is when the step that reopens copies and repeats refused reports may
    try again (`time.monotonic`), None for at once.

    Every method takes the owner's lock (`lock`, reentrant) itself."""

    def __init__(self, lock):
        self._lock = lock
        self.held: dict[str, int | None] = {}
        self.answered: set[str] = set()
        self.digest: dict[str, int] = {}
        self.copies: dict[str, dict] = {}
        self.binds = 0
        self.injected_high = 0
        self.copy_injected: tuple[str, int] | None = None
        self.due: float | None = None

    def __repr__(self) -> str:
        return (f"InHand(held={sorted(self.held, key=int)}, "
                f"answered={sorted(self.answered, key=int)}, "
                f"copies={sorted(self.copies, key=int)}, binds={self.binds})")

    def bind(self) -> None:
        """A new binding starts: its digests and copies start empty."""
        with self._lock:
            self.binds += 1
            self.digest.clear()
            self.copies.clear()
            self.injected_high = 0
            self.copy_injected = None
            self.due = None

    def status(self, mid) -> str | None:
        """`HELD`, `ANSWERED`, or None for an id this launch has nothing of."""
        mid = str(mid)
        with self._lock:
            if mid in self.held:
                return HELD
            return ANSWERED if mid in self.answered else None

    def on_push(self, mid, payload) -> bool:
        """The daemon handed `mid`. True when it is taken here and must not be queued:
        held or answered with a digest on this binding (a second hand-over, dropped), or
        held or answered with none (kept as a copy, one per id)."""
        mid = str(mid)
        with self._lock:
            if mid not in self.held and mid not in self.answered:
                return False
            if mid not in self.digest:
                self.copies.setdefault(mid, payload)
            return True

    def take(self, ids, digest, binds: int) -> bool:
        """The `open_digest` answer for a batch taken from the queue when the bind count
        was `binds`: its ids are held under `digest`. False, and nothing taken, when a
        bind came since."""
        with self._lock:
            if binds != self.binds:
                return False
            for mid in (str(m) for m in ids):
                self.held[mid] = digest
                self.answered.discard(mid)
                self.copies.pop(mid, None)
                if digest is not None:
                    self.digest[mid] = digest
            return True

    def name_of(self, mid) -> int | None:
        """The digest a held id was handed under, its hand's name; None when not held."""
        with self._lock:
            return self.held.get(str(mid))

    def end(self, ids, *, answered: bool) -> set:
        """The turn of `ids` ended: they stop being held, and become answered when it
        ended with an answer. Returns their digests on this binding, which the turn's
        end names. An unanswered id's digest is forgotten: its row waits again."""
        digests = set()
        with self._lock:
            for mid in (str(m) for m in ids):
                was = mid in self.held or mid in self.answered
                self.held.pop(mid, None)
                if answered and was:
                    self.answered.add(mid)
                    if mid in self.digest:
                        digests.add(self.digest[mid])
                    continue
                self.answered.discard(mid)
                if mid in self.digest:
                    digests.add(self.digest.pop(mid))
        return digests

    def release(self, ids) -> None:
        """A hand-in of `ids` failed or raised: they stop being held, and a copy of any
        of them goes in as new mail."""
        with self._lock:
            for mid in (str(m) for m in ids):
                if self.held.pop(mid, "absent") != "absent":
                    self.digest.pop(mid, None)

    def acked(self, digests, binds: int) -> None:
        """A `turn_ended` naming `digests` as handled went through on the binding whose
        bind count was `binds`: their answered ids are settled. An ack read under an
        earlier count named digests the daemon ignored, and settles nothing."""
        named = set(digests)
        with self._lock:
            if binds != self.binds or not named:
                return
            for mid, digest in list(self.digest.items()):
                if digest in named and mid in self.answered:
                    self.answered.discard(mid)
                    del self.digest[mid]

    def copy_ids(self) -> list[str]:
        """The copies waiting to be reopened, lowest id first."""
        with self._lock:
            return sorted(self.copies, key=int)

    def take_copy(self, mid) -> dict | None:
        """The payload of a copy whose message is neither held nor answered now: it
        leaves the copies to go into the queue as new mail. None otherwise."""
        mid = str(mid)
        with self._lock:
            if mid not in self.copies or mid in self.held or mid in self.answered:
                return None
            return self.copies.pop(mid)

    def reopened(self, mid, opened: dict, binds: int) -> str:
        """The daemon answered `open_digest` for the copy of `mid`, asked under bind
        count `binds`. Where the message stands now: `STALE` (a bind came since; the
        answer does not count), `GONE` (the daemon left it out; the copy is forgotten),
        `HELD` or `ANSWERED` (the new digest is its digest on this binding), or `NEW`
        (its turn failed meanwhile; the copy stays for `take_copy`)."""
        mid = str(mid)
        with self._lock:
            if binds != self.binds:
                return STALE
            if mid not in {str(i) for i in opened.get("ids") or ()}:
                self.copies.pop(mid, None)
                return GONE
            status = HELD if mid in self.held else (
                ANSWERED if mid in self.answered else None)
            if status is None:
                return NEW
            self.copies.pop(mid, None)
            self.digest[mid] = opened.get("digest")
            return status

    def injected(self, high, *, copy_digest=None) -> bool:
        """An `injected` naming `high` goes out on this binding. A copy's text-less one
        (`copy_digest` given) goes only above the highest reported: True when it may.
        Any other is always sent, and True."""
        high = int(high)
        with self._lock:
            if copy_digest is not None:
                if high <= self.injected_high:
                    return False
                self.injected_high = high
                self.copy_injected = (str(high), copy_digest)
                return True
            self.injected_high = max(self.injected_high, high)
            return True

    def lowered(self, high) -> tuple[str, int] | None:
        """After an `injected` naming `high` went out: the copy's (id, digest) whose
        text-less `injected` must go once more behind it, because the daemon keeps the
        last id reported and `high` is below that copy's."""
        with self._lock:
            copy = self.copy_injected
            if copy is None or int(high) >= int(copy[0]):
                return None
            return copy

    def wait(self, delay: float) -> None:
        """A try failed: the next is due `delay` seconds from now, unless one is due
        sooner."""
        due = time.monotonic() + delay
        with self._lock:
            if self.due is None or due < self.due or self.due <= time.monotonic():
                self.due = due

    def may_try(self) -> bool:
        """Whether the step may try now; a due time that has passed is cleared."""
        with self._lock:
            if self.due is not None and time.monotonic() < self.due:
                return False
            self.due = None
            return True


def query_owed(socket_path, identity: str, authors: dict, referents: list, *,
               client_type, through=0) -> dict:
    """The daemon's `owed` query on a short connection of its own, with a 0.5 s timeout.
    Raises on any failure. `client_type` is the caller's module's `DaemonClient`.
    `through` is the highest id the caller has reported `injected` on its binding
    (`InHand.injected_high`), sent when above 0: the daemon may read this query before
    that `injected`, and would count the message undelivered."""
    client = client_type(socket_path, timeout=constants.OWED_QUERY_TIMEOUT)
    client.connect()
    params = {"identity": identity, "authors": authors, "referents": referents}
    if int(through) > 0:
        params["through"] = str(through)
    try:
        return client.call("owed", params)
    finally:
        client.close()


__all__ = [
    "ANSWERED",
    "DROPPED",
    "GONE",
    "HELD",
    "InHand",
    "NEW",
    "REOPEN_RETRY_S",
    "STALE",
    "STOPPED",
    "ToolToken",
    "query_owed",
    "register_and_install",
]
