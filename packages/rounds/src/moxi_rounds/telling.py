"""What the lander tells the leads through comms, and the record of every message.

**Through comms, when it is installed.** comms is an optional module of rounds. The
lander runs outside every session, so it sends with comms' `send_as` under `SENDER`,
the send-only name rounds reserves (`module.RESERVED_NAMES`), posture none. Without
comms nothing is sent and nothing is recorded: `moxi rounds next` and `moxi rounds
queue` are then the only places the news shows.

**Only to recorded names.** rounds names no seat: a message goes to a name recorded on
the build (its builder, from its commission), on the round or the project's record (the
round's lead, `leads.of`), or in the rounds config (the project's `director`). Each
name gets its own send, so a name comms refuses does not stop the others. A builder is
sent to only while it can receive (`Teller.can_receive`): comms reads its name `held`
by a running session.

**The record** is one `told` event in the repo's queue file per try (`Teller.tell`):
`key` (the message's own, so it is sent once), `to`, `about`, `text`, and `delivery`,
what became of it:

- one of comms' deliveries (`live`, `unbound`, `waiting`, ...): the message was posted;
  `unbound` means no session holds the name and comms keeps the message for its next;
- `offline`: comms' daemon could not be reached, or could not read the recipient's
  cache. Nothing was sent; the lander tries it again at each pass (`retry`) for
  `UNSENT_S` after its first try, then records it `unsent` and stops trying. A message
  whose reason the lander reads again before each try (the owner's state, for a red
  spell's notice) and finds gone is recorded `unsent` too. While one is still tried
  the lander does not exit (`trying`);
- `refused`: comms refused it (`why` holds its code and words, `never-bound` for a name
  comms has never seen bound); `error`: the send raised. Neither is tried again and
  both read as no delivery;
- `nobody`: there was no name to send to (`why`: no director set, or no lead recorded).
  Recorded whether or not comms is installed, so `queue` and `next` can say so.

`undelivered(queue)` gives the newest record of each send of a message no name
received, which `queue` shows: a message is its `about`, `text` and `member`, so a send
refused beside another of the same text that reached its name is not counted. Old logs
read the same way.

Only records after the newest successful send by the lander remain in that view. A
delivery held for a cold session is neither successful nor undelivered, and a dropped
record is an append-only acknowledgement of an older refusal.
"""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable
from typing import Any

from . import queue_file
from .errors import UnfencedTest

#: The module the send-only name is reserved for, and the name.
MODULE = "rounds"
SENDER = "rounds"
#: What became of a message besides comms' own deliveries.
#: The shared teller's shipped bound. Kept as a public compatibility constant for
#: queue views and older integrations; rounds no longer runs that bound itself.
UNSENT_S = 3600.0
OFFLINE = "offline"
UNSENT = "unsent"
REFUSED = "refused"
ERROR = "error"
NOBODY = "nobody"
DROPPED = "dropped"
NOT_SENT = "not-sent"
#: The deliveries that reached no name.
NOT_DELIVERED = (OFFLINE, UNSENT, REFUSED, ERROR, NOBODY, NOT_SENT)
#: Outcomes that are not a successful send but are not an undelivered notice either.
IGNORED = ("held-cold", DROPPED)
#: comms' outcomes after which nothing was sent and a later try may go.
#: The identity state comms reads for a name a running session holds.
HELD = "held"
#: Load comms when the teller is made (the default of `comms`).
LOAD = object()


def comms_api() -> Any | None:
    """comms' shared teller interface, None when comms is not installed or loads no
    compatible interface."""
    from moxi import modules

    if not modules.available("comms"):
        return None
    found = modules.load("comms", interface=5)
    return found.api if found.ok else None


def _newest(queue: queue_file.Queue) -> list[dict]:
    """The newest record of each send (each `key`), oldest first."""
    newest: dict[str, dict] = {}
    for one in queue.told:
        newest[str(one.get("key"))] = one
    return list(newest.values())


def _indexed_newest(queue: queue_file.Queue) -> list[tuple[int, dict]]:
    """The newest record of each send, with its position among the told records."""
    newest: dict[str, tuple[int, dict]] = {}
    for index, one in enumerate(queue.told):
        newest[str(one.get("key"))] = (index, one)
    return list(newest.values())


def _successful(one: dict) -> bool:
    """Whether a told record is a successful send for the queue's stale boundary."""
    return one.get("delivery") not in (*NOT_DELIVERED, *IGNORED)


def message_of(record: dict) -> tuple:
    """The message a `told` record is a send of: its `about`, `text` and `member`."""
    return (record.get("about"), record.get("text"), tuple(record.get("member") or ()))


def undelivered(queue: queue_file.Queue) -> list[dict]:
    """The newest record of each send of a message no name received, oldest first: a
    message any of whose sends reached a name is left out. Refusals before the lander's
    last successful send, and notices held for a cold session, are stale and left out."""
    indexed = _indexed_newest(queue)
    last_success = max((index for index, one in enumerate(queue.told) if _successful(one)),
                       default=-1)
    reached = {message_of(one) for _index, one in indexed if _successful(one)}
    held = {message_of(one) for _index, one in indexed if one.get("delivery") in IGNORED}
    return [one for index, one in indexed
            if index > last_success and one.get("delivery") in NOT_DELIVERED
            and message_of(one) not in reached and message_of(one) not in held]


def stale(queue: queue_file.Queue) -> list[dict]:
    """The newest final undelivered records before the last successful send, oldest
    first. An offline send is still being tried and is never stale."""
    indexed = _indexed_newest(queue)
    last_success = max((index for index, one in enumerate(queue.told) if _successful(one)),
                       default=-1)
    reached = {message_of(one) for _index, one in indexed if _successful(one)}
    held = {message_of(one) for _index, one in indexed if one.get("delivery") in IGNORED}
    return [one for index, one in indexed
            if index <= last_success and one.get("delivery") in NOT_DELIVERED
            and one.get("delivery") != OFFLINE
            and message_of(one) not in reached and message_of(one) not in held]


def unresolved(queue: queue_file.Queue) -> list[dict]:
    """Every newest unresolved source row from the full append-only record.

    Unlike `undelivered`, this view has no last-success boundary and does not let a
    successful copy hide a failed recipient. A later result or explicit `dropped` row
    under the same local key closes that source.
    """
    failed = {*NOT_DELIVERED, "unbound", "held-cold"}
    return [one for one in _newest(queue) if one.get("delivery") in failed
            and (one.get("delivery") != OFFLINE or one.get("teller_key"))]


def source_line(queue: queue_file.Queue, record: dict) -> int:
    """The one-based queue-file line of `record`, or zero if it is detached."""
    return next((index for index, one in enumerate(queue.events, 1) if one is record), 0)


def legacy_sources(queue: queue_file.Queue) -> list[dict]:
    """The unresolved pre-owner rows that need one owner handover."""
    legacy = {REFUSED, ERROR, "unbound", "held-cold"}
    return [one for one in unresolved(queue)
            if one.get("delivery") in legacy and not one.get("owner")
            and not one.get("teller_key")]


def handover(repo: str, *, comms: Any = LOAD, env=None) -> int:
    """Create the idempotent owner handover for every unresolved legacy source."""
    api = comms_api() if comms is LOAD else comms
    if api is None:
        return 0
    try:
        if not api.queue_owner():
            return 0
    except Exception:  # an unreadable policy is not an owner to hand work to
        return 0
    queue = queue_file.read(repo, env)
    attempted = 0
    for one in legacy_sources(queue):
        line = source_line(queue, one)
        source = str(one.get("key") or "unknown")
        digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
        text = (f"Unresolved legacy notice in {repo}, queue line {line}, recorded "
                f"{one.get('at') or 'at an unknown time'} for {one.get('to') or 'nobody'}: "
                f"{one.get('about') or 'notice'}; delivery {one.get('delivery')}"
                + (f" ({one.get('why')})" if one.get("why") else "")
                + f". Full notice: {one.get('text') or ''} Inspect it with: "
                f"moxi rounds queue --repo {repo}")
        try:
            api.tell(MODULE, SENDER, ("lander-handover", repo, str(line), digest), None,
                     text, to_queue_owner=True, split=True, retry_reserved=True,
                     expires="never", fields={"repo": repo, "source_line": line,
                                               "source_key": source})
        except UnfencedTest:
            raise
        except Exception:  # the same deterministic key is attempted by a later pass
            continue
        attempted += 1
    return attempted


def sends_of(queue: queue_file.Queue, key: str) -> list[dict]:
    """The newest record of each send of the message `key`, each send's key being
    `<key>:<to>`, oldest first."""
    return [one for one in _newest(queue) if str(one.get("key")).startswith(f"{key}:")]


def trying(queue: queue_file.Queue) -> list[dict]:
    """The shared-teller sends still owed a try."""
    return [one for one in _newest(queue) if one.get("retryable") is True]


class Teller:
    """Send the lander's messages through comms' one durable retry state machine.

    The repo queue remains rounds' user-visible record. It receives one row per
    resolved recipient and try, including a row that identifies the configured queue
    owner. `comms` is its API, None for none installed, and `LOAD` loads it.
    """

    def __init__(self, repo: str, *, env=None, comms: Any = LOAD,
                 clock: Callable[[], float] = time.time,
                 say: Callable[[str], None] = print):
        self.repo, self.env, self.clock, self.say = repo, env, clock, say
        self.comms = comms_api() if comms is LOAD else comms

    def can_receive(self, name: str) -> bool:
        """Whether comms reads `name` held by a running session; a name comms does not
        take, a read that raises, or no comms reads as no."""
        if self.comms is None:
            return False
        try:
            return str(self.comms.identity_state(name).state) == HELD
        except UnfencedTest:
            raise
        except Exception:  # noqa: BLE001  (a read that raises reads as no)
            return False

    def record_of(self, key: str) -> dict | None:
        """The newest record of the send `key`, None when there is none."""
        return next((one for one in reversed(queue_file.read(self.repo, self.env).told)
                     if one.get("key") == key), None)

    def tell(self, to: str | None, about: str, key: str, text: str, *,
             why_nobody: str = "", **fields) -> dict | None:
        """Compatibility wrapper for one named copy; new callers should combine all
        named copies with `tell_many` so the owner is resolved and sent once."""
        written = self.tell_many([to] if to else [], about, key, text,
                                 why_nobody=why_nobody, **fields)
        return written[-1] if written else None

    def tell_many(self, to: list[str] | tuple[str, ...], about: str, key: str,
                  text: str, *, why_nobody: str = "", **fields) -> list[dict]:
        """Tell the queue owner and de-duplicated named copies once under `key`."""
        names = list(dict.fromkeys(name for name in to if name))
        teller_key = self.key(key)
        if self.comms is None:
            local = f"{key}:owner"
            if self.record_of(local) is not None:
                return []
            return [self.record(local, None, about, text, NOT_SENT, owner=True,
                                why="comms is not installed", teller_key=list(teller_key),
                                **fields)]
        try:
            told = self.comms.tell(
                MODULE, SENDER, teller_key, names, text, to_queue_owner=True, split=True,
                retry_reserved=True, fields={"repo": self.repo, "source_key": key,
                                              "about": about, **fields},
                why_nobody=why_nobody)
        except UnfencedTest:
            raise
        except Exception as exc:  # an old comms or unread store remains visible
            local = f"{key}:owner"
            if self.record_of(local) is not None:
                return []
            return [self.record(local, None, about, text, ERROR, owner=True,
                                retryable=False, why=str(exc) or type(exc).__name__,
                                teller_key=list(teller_key), **fields)]
        return self.reconcile(told, about=about, key=key, text=text, fields=fields,
                              why_nobody=why_nobody)

    def retry(self, **_ignored) -> list[dict]:
        """Retry the lander's pending shared-teller keys and reconcile their results.

        Retry state belongs only to comms; this method never runs a caller-side retry
        loop or timeout.
        """
        if self.comms is None:
            return []
        try:
            told = self.comms.retry_told(MODULE, prefix=("lander", self.repo))
        except UnfencedTest:
            raise
        except Exception:  # a timer or later lander pass gets another chance
            return []
        written: list[dict] = []
        for one in told:
            source = str(getattr(one, "fields", {}).get("source_key") or "")
            about = str(getattr(one, "fields", {}).get("about") or "notice")
            if not source:
                continue
            fields = {name: value for name, value in getattr(one, "fields", {}).items()
                      if name not in ("repo", "source_key", "about")}
            written.extend(self.reconcile(one, about=about, key=source,
                                          text=str(getattr(one, "text", "")),
                                          fields=fields))
        return written

    def key(self, source: str) -> tuple[str, str, str]:
        """The bounded shared-teller key derived from a repo queue notice key."""
        digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
        return ("lander", self.repo, digest)

    def reconcile(self, told, *, about: str, key: str, text: str, fields: dict,
                  why_nobody: str = "") -> list[dict]:
        """Append each new per-recipient result in shared `told` to the repo queue."""
        owner = ""
        try:
            owner = str(self.comms.queue_owner() or "")
        except Exception:  # the Told still contains every resolved recipient
            pass
        written: list[dict] = []
        sends = tuple(getattr(told, "sends", ()) or ())
        if not sends:
            local = f"{key}:owner"
            delivery = NOT_SENT if getattr(told, "state", "trying") == "trying" else NOBODY
            why = getattr(told, "why", "") or why_nobody or "no recipient resolved"
            if self._changed(local, delivery, 0, why):
                written.append(self.record(
                    local, None, about, text, delivery, owner=True,
                    retryable=getattr(told, "state", "") == "trying", teller_try=0,
                    why=why,
                    teller_key=list(getattr(told, "key", self.key(key))), **fields))
            return written
        for send in sends:
            tries = tuple(getattr(send, "tries", ()) or ())
            attempt = len(tries)
            last = tries[-1] if tries else None
            state = str(getattr(send, "state", "unknown"))
            error = getattr(last, "outcome", None) == ERROR
            delivery = ERROR if error else {
                "trying": OFFLINE, "refused": REFUSED, "unsent": UNSENT,
                "unknown": NOT_SENT, "sending": OFFLINE,
            }.get(state, state)
            why = str(getattr(send, "why", "") or getattr(last, "why", "") or "")
            message_id = getattr(send, "message_id", None) or getattr(last, "message_id", None)
            deliveries = getattr(send, "deliveries", {}) or {}
            for name in tuple(getattr(send, "to", ()) or ()):
                name_delivery = str(deliveries.get(name) or delivery)
                local = f"{key}:{name}"
                if not self._changed(local, name_delivery, attempt, why):
                    continue
                written.append(self.record(
                    local, name, about, text, name_delivery, owner=bool(owner and name == owner),
                    retryable=state in ("trying", "sending"), teller_try=attempt,
                    teller_key=list(getattr(told, "key", self.key(key))), why=why,
                    message_id=message_id, **fields))
        return written

    def _changed(self, key: str, delivery: str, attempt: int, why: str) -> bool:
        newest = self.record_of(key)
        return newest is None or (newest.get("delivery"), newest.get("teller_try"),
                                  newest.get("why")) != (delivery, attempt, why)

    def record(self, key: str, to: str | None, about: str, text: str, delivery: str,
               **fields) -> dict:
        written = queue_file.append(self.repo, {
            "event": queue_file.TOLD, "key": key, "to": to, "about": about, "text": text,
            "delivery": delivery,
            **{name: value for name, value in fields.items() if value is not None}},
            self.env)
        if delivery in NOT_DELIVERED:
            self.say(f"lander of {self.repo}: {about} to {to or 'nobody'}: {delivery}"
                     + (f" ({fields['why']})" if fields.get("why") else ""))
        return written


__all__ = ["MODULE", "SENDER", "UNSENT_S", "OFFLINE", "UNSENT", "REFUSED", "ERROR",
           "NOBODY", "DROPPED", "NOT_SENT", "NOT_DELIVERED", "IGNORED", "HELD", "LOAD",
           "comms_api", "handover", "legacy_sources", "message_of", "source_line",
           "undelivered", "unresolved", "stale", "sends_of", "trying", "Teller"]
