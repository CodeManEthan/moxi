"""Granted senders: a name comms forms for one launch, which sends to one recipient.

`grant_sender` records the grant in comms.db. The name is the recipient's name, a dash
and the word, in the recipient's scope, the way a scoped sender's name is formed
(`builder@acme` and `subconscious` give `builder-subconscious@acme`). `claim` answers
the first claim only: it mints a credential, stores the hash, and hands the credential
back once. `deliver` posts one message from that sender to its recipient, carrying the
invocation id beside the message. `revoke_grant` revokes a grant and frees its name.
The reconcile of send-only names does the same for a grant still unclaimed past the
bound it was given, one whose claiming process is gone, or one whose launch has ended.
The daemon's start and the doctor both reconcile, so they revoke there too. While the
grant is unrevoked, no session binds the name, no program registers it and nobody mails
it. A revoked grant's name is free. The grant id is not a credential, and the credential
is never written down here except as its hash. `ROUTE` is turns' report route `session`,
which claims and posts with strings only.
"""

from __future__ import annotations

import calendar
import hashlib
import hmac
import logging
import os
import secrets
import sqlite3
import time
from dataclasses import dataclass

from moxi.store import transaction

from . import machine_line, scoped
from .bindings import TIMESTAMP_FMT, stamp
from .client import DaemonClient, DaemonError, DaemonNoAnswer, DaemonOffline
from .mcp.tokens import root_ended
from .membership import DEFAULT_PROC, TREE, Root, gone
from .paths import daemon_socket
from .store import StoreRefused, open_read, open_write
from .store.schema import GRANT_POST_KINDS

log = logging.getLogger("comms.grants")

#: Why `grant_sender` wrote nothing: something already holds the name or the word.
GRANT_CONFLICT = "grant-conflict"
#: Why a claim or a send wrote nothing.
GRANT_REFUSED = "grant-refused"
#: What `deliver` answers. `UNKNOWN` is a post whose answer never came: it may have
#: been posted. The other two are settled.
POSTED, REFUSED, UNKNOWN = "posted", "refused", "unknown"
#: The daemon capability a granted send needs.
GRANTED_CAPABILITY = "granted-senders"
#: The daemon capability a finding needs. Without it a finding would be stored as a
#: final report, so a client posts none until the hello lists this.
FINDING_CAPABILITY = "grant-findings"
#: What a granted post carries to turns.
POST_KINDS = GRANT_POST_KINDS
#: Why a sweep revokes a grant. One grant can meet more than one, joined in this order.
WHY_LAUNCH = "its launch has ended"
WHY_PROCESS = "its claiming process is gone"
WHY_UNCLAIMED = "it was unclaimed past its bound"


class GrantError(Exception):
    """A granted-sender call wrote nothing. `code` is the refusal, `str()` its words."""

    code = ""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class GrantConflict(GrantError):
    """`grant-conflict`: a binding, a send-only name, a scoped word or an unrevoked
    grant holds what this call asked for. `holders` names which, in that order."""

    code = GRANT_CONFLICT

    def __init__(self, reason: str, *, holders: tuple[str, ...] = ()):
        super().__init__(reason)
        self.holders = holders


class GrantRefused(GrantError):
    """`grant-refused`: the grant cannot be claimed, or a send under it posted nothing."""

    code = GRANT_REFUSED


@dataclass(frozen=True)
class Claim:
    """What the first claim of a grant hands back. `credential` is the secret, and it
    is left out of `repr`."""

    grant_id: str
    credential: str
    name: str
    recipient: str

    def __repr__(self) -> str:
        return (f"Claim(grant_id={self.grant_id!r}, name={self.name!r}, "
                f"recipient={self.recipient!r})")


@dataclass(frozen=True)
class Delivery:
    """What `deliver` answers. `outcome` is `POSTED`, `REFUSED` or `UNKNOWN`.

    `reason` is set when nothing is known to have been posted, and when a post left
    this process and got no answer. `message_id` is set when the daemon accepted the
    message. The report's text is not here: comms does not hand it back.
    """

    outcome: str
    reason: str = ""
    message_id: str | None = None


# --------------------------------------------------------------------------- reads

def _rows(conn, sql: str, params=()) -> list:
    """`sql`'s rows as `sqlite3.Row`s, leaving the connection's own row factory as it
    is. A store that has no `grants` table yet holds no grant."""
    cur = conn.cursor()
    cur.row_factory = sqlite3.Row
    try:
        return cur.execute(sql, params).fetchall()
    except sqlite3.OperationalError as exc:
        if "no such table: grants" in str(exc):
            return []
        raise


def lookup(conn, qualified: str):
    """The unrevoked grant of `qualified`, or None."""
    if not isinstance(qualified, str) or not qualified:
        return None
    found = _rows(conn, "SELECT * FROM grants WHERE name = ? AND revoked = 0",
                  (qualified,))
    return found[0] if found else None


def for_send(conn, qualified: str):
    """The grant a send under `qualified` is checked against.

    The unrevoked grant when one holds the name, else the newest revoked grant of
    that name, else None. A revoked name is free for a later grant or a binding; a
    send that still names it is refused before anything is posted.
    """
    live = lookup(conn, qualified)
    if live is not None:
        return live
    found = _rows(conn,
                  "SELECT * FROM grants WHERE name = ? AND revoked = 1 "
                  "ORDER BY revoked_at DESC LIMIT 1", (qualified,))
    return found[0] if found else None


def credential_matches(stored, token) -> bool:
    """Does `token` hash to the stored credential hash? A missing hash matches nothing."""
    if not isinstance(stored, str) or not stored or not isinstance(token, str):
        return False
    return hmac.compare_digest(stored, _credential_hash(token))


def unmailable(conn, qualified: str) -> bool:
    """Does an unrevoked grant hold `qualified`? No session can bind it, so nobody
    mails it."""
    return lookup(conn, qualified) is not None


def bind_refusal(row) -> str:
    """The daemon's words refusing a bind of the granted name in `row`."""
    return (f"{row['name']} is a granted sender for {row['recipient']}: "
            "no session binds it")


def register_refusal(row) -> str:
    """The words refusing a program's registration of the granted name in `row`."""
    return (f"{row['name']} is a granted sender for {row['recipient']}: "
            "no program registers it")


def _conflicts(conn, name: str, word: str) -> list[tuple[str, str]]:
    """(holder, sentence) for each thing that holds `name` or `word`, in the order a
    refusal names them."""
    found = []
    row = scoped.word_row(conn, word)
    if row is not None:
        who = " and ".join(scoped.declarers(row)) or "a module"
        found.append(("scoped-word",
                      f"the word {word} is a scoped word {who} declares"))
    why = scoped.held(conn, name)
    if why == "a live session holds it":
        found.append(("binding", f"a live session holds {name}"))
    elif why:
        found.append(("send-only", f"{name} is a send-only name"))
    if lookup(conn, name) is not None:
        found.append(("grant", f"an unrevoked grant holds {name}"))
    return found


def _raise_conflict(name: str, found: list[tuple[str, str]]) -> None:
    detail = "; ".join(sentence for _, sentence in found)
    raise GrantConflict(f"{name} can't be granted: {detail}",
                        holders=tuple(token for token, _ in found))


# --------------------------------------------------------------------------- the grant

def _duration(unclaimed_s) -> float:
    """`unclaimed_s` as a duration of zero or more seconds. Raises `ValueError`."""
    if isinstance(unclaimed_s, bool) or not isinstance(unclaimed_s, (int, float)):
        raise ValueError("unclaimed_s is a duration in seconds, zero or more")
    if unclaimed_s < 0 or unclaimed_s != unclaimed_s or unclaimed_s == float("inf"):
        raise ValueError("unclaimed_s is a duration in seconds, zero or more")
    return float(unclaimed_s)


def _launch(launch) -> str:
    """The launch id, checked. Raises `ValueError` when it names nothing."""
    if not isinstance(launch, str) or not launch.strip():
        raise ValueError("launch names the launch the grant belongs to")
    return launch


def grant_sender(recipient: str, word: str, launch: str, *, unclaimed_s: float,
                 target=None, env=None, clock=time.time) -> str:
    """Grant `recipient` a sender of `word` for `launch`, and return the grant's id.

    The name is `scoped.form`'s. `unclaimed_s` is how long, in seconds, the grant may
    stay unclaimed. Raises `ValueError` for a recipient that is not a comms name, a
    word that is not one, a launch that names nothing, or a bound that is not a
    duration of zero or more. Raises `GrantConflict` when something already holds the
    name or the word, with nothing written.
    """
    name = scoped.form(recipient, word)
    recipient_q = scoped.parent_of(recipient)
    launch = _launch(launch)
    bound = _duration(unclaimed_s)
    conn = open_write(target, env=env)
    conn.row_factory = sqlite3.Row
    try:
        try:
            with transaction(conn):
                found = _conflicts(conn, name, word)
                if found:
                    _raise_conflict(name, found)
                grant_id = secrets.token_hex(16)
                conn.execute(
                    "INSERT INTO grants(id, name, recipient, word, launch, claimed, "
                    "revoked, granted_at, unclaimed_s) VALUES (?, ?, ?, ?, ?, 0, 0, ?, ?)",
                    (grant_id, name, recipient_q, word, launch, stamp(clock()), bound))
        except sqlite3.IntegrityError:
            found = _conflicts(conn, name, word)
            if found:
                _raise_conflict(name, found)
            raise
    finally:
        conn.close()
    log.info("granted %s to %s for launch %s", name, recipient_q, launch)
    return grant_id


# --------------------------------------------------------------------------- the claim

def _credential_hash(credential: str) -> str:
    """The credential's SHA-256, lowercase hex. The credential itself is not stored."""
    return hashlib.sha256(credential.encode()).hexdigest()


def _by_id(conn, grant_id: str):
    found = _rows(conn, "SELECT * FROM grants WHERE id = ?", (grant_id,))
    return found[0] if found else None


def _epoch(text: str) -> float:
    return calendar.timegm(time.strptime(text, TIMESTAMP_FMT))


def _unclaimed_past(row, now: float) -> bool:
    """Is `row` still unclaimed once `unclaimed_s` has passed? A stamp that can't be
    read is not past: a failed read is not a reason to revoke."""
    if row["claimed"]:
        return False
    try:
        granted = _epoch(row["granted_at"])
    except (TypeError, ValueError):
        return False
    return now > granted + float(row["unclaimed_s"])


def _mark_revoked(conn, grant_id: str, at: str) -> int:
    """Revoke `grant_id` when it is not already, and return how many rows that wrote."""
    cur = conn.execute("UPDATE grants SET revoked = 1, revoked_at = ? "
                       "WHERE id = ? AND revoked = 0", (at, grant_id))
    return cur.rowcount


def _refuse_claim(row, now: float) -> None:
    if row is None:
        raise GrantRefused("no such grant")
    name = row["name"]
    if row["revoked"]:
        raise GrantRefused(f"{name} is revoked")
    if _unclaimed_past(row, now):
        raise GrantRefused(f"{name} was unclaimed past its bound, so it is revoked")
    if row["claimed"]:
        raise GrantRefused(f"{name} is already claimed")
    raise GrantRefused(f"{name} can't be claimed")


def _start_of(proc, pid: int) -> str | None:
    """The start time `proc` reports for `pid`, or None when the read can't say."""
    try:
        st = proc.stat(pid)
    except Exception:                                            # noqa: BLE001
        return None
    if not st or len(st) < 2 or not isinstance(st[1], str) or not st[1]:
        return None
    return st[1]


def claim(grant_id: str, *, target=None, env=None, clock=time.time,
          proc=None) -> Claim:
    """Claim `grant_id` and return its credential, once.

    The credential is minted here and only its hash is stored, with the pid and start
    time of the process that claimed. A second claim, an unknown id, a revoked grant,
    or a grant still unclaimed past its bound, raises `GrantRefused`. The late one is
    revoked first. Raises `ValueError` when `grant_id` is not a string.
    """
    if not isinstance(grant_id, str):
        raise ValueError("grant_id is the id grant_sender returned")
    if not grant_id:
        raise GrantRefused("no such grant")
    proc = DEFAULT_PROC if proc is None else proc
    conn = open_write(target, env=env)
    conn.row_factory = sqlite3.Row
    try:
        # A late grant is revoked in this transaction, which commits before the
        # refusal is raised: raising inside it would roll the revocation back.
        # The fields the answer needs are copied out before the connection closes:
        # a row does not outlive it.
        with transaction(conn):
            now = clock()
            row = _by_id(conn, grant_id)
            won = False
            credential = None
            name = recipient = None
            if row is not None and not row["revoked"] and _unclaimed_past(row, now):
                _mark_revoked(conn, row["id"], stamp(now))
            elif row is not None and not row["revoked"] and not row["claimed"]:
                credential = secrets.token_urlsafe(32)
                pid = os.getpid()
                cur = conn.execute(
                    "UPDATE grants SET claimed = 1, credential_hash = ?, claim_pid = ?, "
                    "claim_started = ?, claimed_at = ? WHERE id = ? AND claimed = 0 "
                    "AND revoked = 0",
                    (_credential_hash(credential), pid, _start_of(proc, pid),
                     stamp(now), grant_id))
                if cur.rowcount == 1:
                    won = True
                    name, recipient = row["name"], row["recipient"]
                else:
                    row = _by_id(conn, grant_id)
            kept = None if row is None else {
                "name": row["name"], "revoked": row["revoked"], "claimed": row["claimed"],
                "granted_at": row["granted_at"], "unclaimed_s": row["unclaimed_s"]}
    finally:
        conn.close()
    if not won:
        _refuse_claim(kept, now)
    log.info("claimed %s as %s", grant_id, name)
    return Claim(grant_id, credential, name, recipient)


# --------------------------------------------------------------------------- revocation

def revoke_grant(grant_id: str, *, target=None, env=None, clock=time.time) -> None:
    """Revoke `grant_id` and free its name.

    An unknown id, an empty string, and a grant already revoked do nothing. An empty
    string does not open the store. Raises `ValueError` when `grant_id` is not a string.
    """
    if not isinstance(grant_id, str):
        raise ValueError("grant_id is the id grant_sender returned")
    if not grant_id:
        return
    conn = open_write(target, env=env)
    conn.row_factory = sqlite3.Row
    name = None
    try:
        with transaction(conn):
            row = _by_id(conn, grant_id)
            if row is not None and not row["revoked"]:
                name = row["name"]
                _mark_revoked(conn, grant_id, stamp(clock()))
    finally:
        conn.close()
    if name is not None:
        log.info("revoked %s (%s)", grant_id, name)


def _process_gone(row, proc) -> bool:
    """Is the claiming process proved gone?

    An unclaimed grant has no process. A start time that was not stored is not a
    changed start: a later read that succeeds does not revoke, and only a pid proved
    gone does. A read that fails proves nothing.
    """
    if not row["claimed"]:
        return False
    pid = row["claim_pid"]
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return False
    started = row["claim_started"]
    if isinstance(started, str) and started:
        return root_ended(Root(pid, started, TREE), proc)
    try:
        st = proc.stat(pid)
    except Exception:                                            # noqa: BLE001
        return False
    if st is not None:
        return False
    return gone(proc, pid)


def _sweep_why(row, now: float, proc, ended: set[str] | None) -> str | None:
    """Why `row` is revoked now, or None when it still stands."""
    reasons = []
    if ended is not None and row["launch"] in ended:
        reasons.append(WHY_LAUNCH)
    if _process_gone(row, proc):
        reasons.append(WHY_PROCESS)
    if _unclaimed_past(row, now):
        reasons.append(WHY_UNCLAIMED)
    if not reasons:
        return None
    return "; ".join(reasons)


def ended_launch_ids() -> set[str] | None:
    """The launch ids the launcher lists with `live` false, or None when that list
    can't be read.

    None, and a launch that is not in the set, are not evidence the launch has ended.
    The launcher's list leaves out a launch that failed before it had a process, and
    it keeps only its newest launches, so a grant for one of those stays until
    `revoke_grant`.
    """
    from moxi import modules

    found = modules.load("launcher", interface=2)
    if found.state != modules.PRESENT or found.api is None:
        return None
    try:
        running = found.api.running(live_only=False)
    except Exception:                                            # noqa: BLE001
        log.debug("the list of ended launches could not be read")
        return None
    ended = set()
    for row in running:
        if getattr(row, "live", True) is False:
            ident = getattr(row, "request_id", None)
            if isinstance(ident, str) and ident:
                ended.add(ident)
    return ended


def _ended_launches(reader) -> set[str] | None:
    """What `reader` says has ended, or None when it cannot tell. None revokes nothing
    for a launch having ended."""
    if reader is None:
        reader = ended_launch_ids
    try:
        found = reader()
        if found is None:
            return None
        return {item for item in found if isinstance(item, str) and item}
    except Exception:                                            # noqa: BLE001
        log.debug("the list of ended launches could not be read")
        return None


def sweep(conn, *, clock=time.time, proc=None, launches=None) -> list[tuple[str, str, str]]:
    """Revoke every unrevoked grant on `conn` whose claim has ended.

    A grant goes when it is still unclaimed past its bound, when its claiming process
    is proved gone, or when `launches` names its launch as ended. `launches` answers
    those launch ids, or None when it cannot tell; None, the default, reads the
    launcher. A launch it does not name is not treated as ended. Returns `(grant id,
    name, why)` for each grant this call revoked.
    """
    proc = DEFAULT_PROC if proc is None else proc
    ended = _ended_launches(launches)
    now = clock()
    at = stamp(now)
    revoked = []
    for row in _rows(conn, "SELECT * FROM grants WHERE revoked = 0 ORDER BY name, id"):
        grant_id = str(row["id"])
        marked = None
        with transaction(conn):
            current = _by_id(conn, grant_id)
            if current is not None and not current["revoked"]:
                why = _sweep_why(current, now, proc, ended)
                if why is not None and _mark_revoked(conn, grant_id, at) == 1:
                    marked = (grant_id, str(current["name"]), why)
        if marked is not None:
            revoked.append(marked)
            log.info("revoked %s (%s): %s", *marked)
    return revoked


# --------------------------------------------------------------------------- the send

def _read_grant(grant_id: str, target, env):
    """The grant row, or `(None, reason)` when the store can't be read."""
    try:
        conn = open_read(target, env=env)
    except (StoreRefused, sqlite3.Error, OSError) as exc:
        return None, str(exc)
    conn.row_factory = sqlite3.Row
    try:
        return _by_id(conn, grant_id), None
    except sqlite3.Error as exc:
        return None, str(exc)
    finally:
        conn.close()


def _deliver_refusal(row, claim: Claim) -> str | None:
    """Why this claim posts nothing, or None when the grant still accepts it."""
    if row is None:
        return "no such grant"
    name = row["name"]
    if row["revoked"]:
        return f"{name} is revoked"
    if claim.name != name or claim.recipient != row["recipient"]:
        return f"{name} sends only to {row['recipient']}"
    if not credential_matches(row["credential_hash"], claim.credential):
        return "posting credential refused"
    return None


def _post_granted(row, credential: str, content: str, invocation: str, kind: str,
                  env) -> Delivery:
    """Post through the daemon. A request that left and got no answer is `UNKNOWN`."""
    client = None
    try:
        try:
            client = DaemonClient(daemon_socket(env)).connect()
        except (DaemonOffline, OSError) as exc:
            return Delivery(REFUSED, str(exc))
        if GRANTED_CAPABILITY not in (client.capabilities or ()):
            return Delivery(REFUSED, "the comms daemon has no granted senders")
        if kind == "finding" and FINDING_CAPABILITY not in (client.capabilities or ()):
            return Delivery(REFUSED, "the comms daemon does not take findings; "
                            "restart it before streaming them")
        try:
            answer = client.send(row["name"], credential, content, report=invocation,
                                 report_kind=kind)
        except DaemonNoAnswer:
            return Delivery(UNKNOWN, "the daemon did not answer, so this message may "
                            "have been posted")
        except DaemonError as exc:
            return Delivery(REFUSED, str(exc))
        return Delivery(POSTED, message_id=str(answer["message_id"]))
    finally:
        if client is not None:
            client.close()


def deliver(claim, invocation: str, text: str, *, kind: str = "report", target=None,
            env=None) -> Delivery:
    """Post one message from `claim` to its recipient and return what became of it.

    The message carries `[no reply]` and asks to steer (`machine_line.INTERRUPT_TOKEN`),
    and `invocation` rides with it for the recipient's hand-in. The daemon accepts it before this returns, or
    the result says why nothing was posted. A revoked grant, a wrong credential, a
    claim that names anyone but the grant's recipient, or a daemon that refuses the
    post, answers `REFUSED` with nothing posted. A post that left this process and
    got no answer answers `UNKNOWN`: it may have been posted. Raises `ValueError`
    when `claim` is not a `Claim`, or `invocation` or `text` is not a string, or
    `invocation` is empty.
    """
    if not isinstance(claim, Claim):
        raise ValueError("claim is what claim returned")
    if not isinstance(invocation, str) or not invocation.strip():
        raise ValueError("invocation names the report")
    if not isinstance(text, str):
        raise ValueError("text is the message")
    if kind not in POST_KINDS:
        raise ValueError("kind is one of " + ", ".join(POST_KINDS))
    row, unread = _read_grant(claim.grant_id, target, env)
    if unread is not None:
        return Delivery(REFUSED, unread)
    reason = _deliver_refusal(row, claim)
    if reason is not None:
        return Delivery(REFUSED, reason)
    content = machine_line.compose([row["recipient"]], text,
                                   posture=machine_line.POSTURE_NONE, interrupt=True)
    posted = _post_granted(row, claim.credential, content, invocation, kind, env)
    if posted.outcome == POSTED:
        log.info("posted %s under %s for %s", posted.message_id, row["name"],
                 row["recipient"])
    return posted


# --------------------------------------------------------------------------- the route

#: Between the grant id and the credential in a route's claim. The grant id is hex and
#: the credential is URL-safe base64, so neither holds one.
_CLAIM_SEP = "."


class ReportRoute:
    """turns' report route `session`: a child's accepted report, posted to its parent.

    turns holds the claim as one string, so `claim` answers the grant id and the
    credential joined, and `deliver` takes that string back. The credential stays in
    the memory of the process that claimed; comms keeps only its hash.
    """

    def claim(self, grant: str) -> str:
        """Claim `grant` and answer the string `deliver` takes. Raises `GrantRefused`
        when the grant can't be claimed, and `ValueError` when `grant` is not a
        string."""
        got = claim(grant)
        return f"{got.grant_id}{_CLAIM_SEP}{got.credential}"

    def deliver(self, claim: str, invocation: str, text: str) -> str | None:
        """Post `text` under `claim`. None when the daemon accepted it, else why not.

        A post that left and got no answer may have been posted, but nothing confirms
        it, so it answers its reason as a refusal does.
        """
        grant_id, sep, credential = claim.partition(_CLAIM_SEP) \
            if isinstance(claim, str) else ("", "", "")
        if not (grant_id and sep and credential):
            return "the claim is not one this route answered"
        row, unread = _read_grant(grant_id, None, None)
        if unread is not None:
            return unread
        if row is None:
            return "no such grant"
        whole = Claim(grant_id, credential, row["name"], row["recipient"])
        try:
            posted = deliver(whole, invocation, text)
        except ValueError as exc:
            return str(exc)
        if posted.outcome == POSTED:
            return None
        return posted.reason or f"the post was {posted.outcome}"

    def finding(self, claim: str, invocation: str, text: str) -> str | None:
        """Post `text` as a finding. None when the daemon accepted it, else why not."""
        grant_id, sep, credential = claim.partition(_CLAIM_SEP) \
            if isinstance(claim, str) else ("", "", "")
        if not (grant_id and sep and credential):
            return "the claim is not one this route answered"
        row, unread = _read_grant(grant_id, None, None)
        if unread is not None:
            return unread
        if row is None:
            return "no such grant"
        whole = Claim(grant_id, credential, row["name"], row["recipient"])
        try:
            posted = deliver(whole, invocation, text, kind="finding")
        except ValueError as exc:
            return str(exc)
        if posted.outcome == POSTED:
            return None
        return posted.reason or f"the post was {posted.outcome}"


#: The object turns loads from the `session` entry of `moxi.turns.report_routes`.
ROUTE = ReportRoute()
