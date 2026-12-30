"""Owner-aware lander notices and their append-only queue record.

Each logical notice uses comms' shared teller once, with the configured queue owner as
a primary recipient and the recorded lead, live builder or director as de-duplicated
copies. Comms owns retry state under one derived key. A later lander or the rounds timer
calls `retry_told`; rounds never starts a second timeout or retry machine.

Red or oversized notices keep their full text in the repo queue's notice directory.
When comms refuses the preview, the recipient gets one retry with just the file pointer.
The repo queue keeps each resolved recipient's newest outcome under a stable local key
and marks the configured owner. With no comms it still records an unattempted owner
obligation. `unresolved` reads failures from the full
append-only record until a later result or explicit dropped row closes the same key.
`Teller.retry` reads those rows once and answers from the newest of each key while it
runs. A result is written only after a second look under the queue file's lock, and after
a dropped row only a result that reached someone is.
`handover` gives each unresolved pre-owner source to the first configured owner once;
the source remains unresolved until the drop command records a person's resolution.
"""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable
from typing import Any

from moxi import files, times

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
#: The comms interface of the queue owner route, and the one that adds the heads-up
#: (`tell(heads_up=...)`) for an alert its recipient hasn't read.
OWNER_INTERFACE = 5
HEADS_UP_INTERFACE = 6
#: The number of items named in a notice's list before counting the rest.
PREVIEW_ITEMS = 5
#: The characters one listed name takes in a preview.
PREVIEW_ITEM_CHARS = 240
#: A preview bound for older comms installations that do not expose the cap.
LEGACY_PREVIEW_CHARS = 2000


def preview(items: list, describe: Callable[[Any], str], *, separator: str = ", ") -> str:
    """The first items in a notice's list, and a count of any more."""
    shown = separator.join(_clip(describe(one), PREVIEW_ITEM_CHARS)
                           for one in items[:PREVIEW_ITEMS])
    remaining = len(items) - PREVIEW_ITEMS
    return f"{shown}{separator}{remaining} more" if remaining > 0 else shown


def _clip(text: str, limit_chars: int) -> str:
    if len(text) <= limit_chars:
        return text
    return text[:max(0, limit_chars - 3)].rstrip() + "..."


def comms_api() -> Any | None:
    """comms' shared teller interface, None when comms is not installed or loads no
    compatible interface."""
    return comms_at()[0]


def comms_at() -> tuple[Any | None, int]:
    """comms' shared teller interface and the interface it was loaded at:
    `HEADS_UP_INTERFACE` where comms offers it, else `OWNER_INTERFACE`; `(None, 0)` when
    comms is not installed or offers neither."""
    from moxi import modules

    if not modules.available("comms"):
        return None, 0
    for interface in (HEADS_UP_INTERFACE, OWNER_INTERFACE):
        found = modules.load("comms", interface=interface)
        if found.ok:
            return found.api, interface
    return None, 0


def _newest(queue: queue_file.Queue) -> list[dict]:
    """The newest record of each send (each `key`), oldest first."""
    newest: dict[str, dict] = {}
    for one in queue.told:
        newest[str(one.get("key"))] = one
    return list(newest.values())


def _newest_of(queue: queue_file.Queue, key: str) -> dict | None:
    """The newest record of the send `key`, None when there is none."""
    return next((one for one in reversed(queue.told) if one.get("key") == key), None)


def _reached(delivery: Any) -> bool:
    """Whether `delivery` is the outcome of a send that reached a name."""
    return delivery not in (*NOT_DELIVERED, *IGNORED)


def message_of(record: dict) -> tuple:
    """The message a `told` record is a send of: its `about`, `text` and `member`."""
    return (record.get("about"), record.get("text"), tuple(record.get("member") or ()))


def unresolved(queue: queue_file.Queue) -> list[dict]:
    """Every newest unresolved source row from the full append-only record.

    A later successful send of another message closes nothing, and a successful copy
    does not hide a failed recipient. A later result or explicit `dropped` row under the
    same local key closes that source.
    """
    resolved = {str(one.get("key")) for one in queue.told
                if one.get("delivery") == DROPPED}
    return [one for one in _newest(queue)
            if str(one.get("key")) not in resolved
            and (one.get("delivery") in NOT_DELIVERED
                 or (one.get("delivery") in ("unbound", "held-cold")
                     and not one.get("teller_key")))
            and (one.get("delivery") != OFFLINE or one.get("teller_key"))]


def unresolved_rows(*, env=None,
                    read: Callable[[str], queue_file.Queue | None] | None = None
                    ) -> list[dict]:
    """Every repo's unresolved queue notice as a page-safe row. `read` gives each
    repo's queue, by the repo's name, for a caller that read them already; a repo it
    gives None for has no rows. Each queue is read whole when it is left out."""
    root = queue_file.queue_dir("placeholder", env).parent
    if not root.is_dir():
        return []
    rows = []
    for entry in sorted(root.iterdir(), key=lambda path: path.name):
        if not entry.is_dir():
            continue
        queue = queue_file.read(entry.name, env) if read is None else read(entry.name)
        if queue is None:
            continue
        for one in unresolved(queue):
            rows.append({
                "repo": entry.name, "line": source_line(queue, one),
                "key": str(one.get("key") or ""), "to": one.get("to"),
                "about": one.get("about"), "delivery": str(one.get("delivery") or ""),
                "owner": bool(one.get("owner")), "why": one.get("why"),
                "at": one.get("at"), "text": one.get("text"),
            })
    return rows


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
    except UnfencedTest:
        raise
    except Exception:  # an unreadable policy is not an owner to hand work to
        return 0
    queue = queue_file.read(repo, env)
    attempted = 0
    for one in legacy_sources(queue):
        line = source_line(queue, one)
        source = str(one.get("key") or "unknown")
        digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
        text = (f"Unresolved legacy notice in {repo}, queue line {line}, recorded "
                f"{times.moment(one['at']) if one.get('at') else 'at an unknown time'} "
                f"for {one.get('to') or 'nobody'}: "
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


def _needs_submission(record: dict) -> bool:
    """Whether a local source row was written before comms accepted its teller key."""
    if "unsubmitted" in record:
        return bool(record["unsubmitted"])
    return (record.get("to") is None
            and record.get("teller_try") is None
            and record.get("delivery") in (NOT_SENT, ERROR))


def _waits_for_submission(newest: dict | None) -> bool:
    """Whether a key's `newest` row is a local source that still needs submission."""
    return newest is not None and _needs_submission(newest)


def _new_result(delivery: str, attempt: int, why: str) -> Callable[[dict | None], bool]:
    """Whether a key's newest row lacks this result. A row dropped by hand closes its
    key, so after one only a result that reached someone is new."""
    def owed(newest: dict | None) -> bool:
        if newest is None:
            return True
        if newest.get("delivery") == DROPPED and not _reached(delivery):
            return False
        return (newest.get("delivery"), newest.get("teller_try"),
                newest.get("why")) != (delivery, attempt, why)
    return owed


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
        #: The newest `told` row of each key while `retry` runs, None outside it.
        self._kept_newest: dict[str, dict] | None = None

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

    def owner_of(self, session: str) -> str | None:
        """The comms name currently bound to `session`, or None when comms is absent,
        no live binding owns that session, or the read raises."""
        if self.comms is None or not session:
            return None
        try:
            owner = self.comms.owner(session)
        except UnfencedTest:
            raise
        except Exception:  # noqa: BLE001 -- an unreadable owner reads as no bound name
            return None
        identity = getattr(owner, "identity", None)
        return identity if isinstance(identity, str) and identity else None

    def queue_owner(self) -> str:
        """The configured queue owner's comms name, empty when none is set, comms is
        absent, or the read raises."""
        if self.comms is None:
            return ""
        try:
            return str(self.comms.queue_owner() or "")
        except UnfencedTest:
            raise
        except Exception:  # noqa: BLE001  (an unreadable policy reads as no owner)
            return ""

    def record_of(self, key: str) -> dict | None:
        """The newest record of the send `key`, None when there is none. While
        `retry` runs, the rows it read once at its start answer; outside it the
        file is read, as before."""
        if self._kept_newest is not None:
            return self._kept_newest.get(key)
        return _newest_of(queue_file.read(self.repo, self.env), key)

    def tell(self, to: str | None, about: str, key: str, text: str, *,
             why_nobody: str = "", **fields) -> dict | None:
        """Compatibility wrapper for one named copy; new callers should combine all
        named copies with `tell_many` so the owner is resolved and sent once."""
        written = self.tell_many([to] if to else [], about, key, text,
                                 why_nobody=why_nobody, **fields)
        return written[-1] if written else None

    def tell_many(self, to: list[str] | tuple[str, ...], about: str, key: str,
                  text: str, *, why_nobody: str = "", summary: str | None = None,
                  **fields) -> list[dict]:
        """Tell the owner and named copies under `key`. Keep a file for a supplied
        `summary` or when the text needs shortening."""
        names = list(dict.fromkeys(name for name in to if name))
        teller_key = self.key(key)
        cap_chars = getattr(self.comms, "MAX_CONTENT_LENGTH", LEGACY_PREVIEW_CHARS * 2)
        # Each send has one recipient. Leave half the cap for the routing line and tags.
        budget_chars = cap_chars // 2
        if summary is not None or len(text) > budget_chars:
            digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
            path = queue_file.queue_dir(self.repo, self.env) / "notices" / f"{digest}.txt"
            if not path.is_file():
                files.atomic_write(path, text + "\n")
            shortest = f"Full notice: {path}"
            words = _clip(summary if summary is not None else text,
                          budget_chars - len(shortest) - 1)
            text = f"{words}\n{shortest}"
            fields.update(notice_file=str(path), short_notice=shortest)
        if self.comms is None:
            local = f"{key}:owner"
            if self.record_of(local) is not None:
                return []
            return [self.record(local, None, about, text, NOT_SENT, owner=True,
                                why="comms is not installed", teller_key=list(teller_key),
                                source_key=key, recipients=names,
                                why_nobody=why_nobody, unsubmitted=True, **fields)]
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
                                teller_key=list(teller_key), source_key=key,
                                recipients=names, why_nobody=why_nobody,
                                unsubmitted=True, **fields)]
        return self.reconcile(told, about=about, key=key, text=text, fields=fields,
                              why_nobody=why_nobody)

    def retry(self, *, reread: Callable[[Any, dict], str | None] | None = None
              ) -> list[dict]:
        """Retry the lander's pending shared-teller keys and reconcile their results.

        Retry state belongs only to comms; this method never runs a caller-side retry
        loop or timeout. Only a local source row written before comms accepted its key
        is submitted under that deterministic key; rows already backed by comms are
        never resubmitted after comms' keep window expires. Existing teller records are
        read as well as retried, closing the gap after comms completed a send but before
        rounds appended its result.
        """
        if self.comms is None:
            return []
        queue = queue_file.read(self.repo, self.env)
        self._kept_newest = {str(one.get("key")): one for one in queue.told}
        try:
            return self._retry_kept(queue, reread=reread)
        finally:
            self._kept_newest = None

    def _retry_kept(self, queue: queue_file.Queue, *,
                    reread: Callable[[Any, dict], str | None] | None = None
                    ) -> list[dict]:
        """The body of `retry`, while `_kept_newest` holds the `told` rows it read
        once: submit what comms has not taken, retry what it holds, and reconcile
        every result it reports."""
        told_by_key: dict[tuple[str, ...], Any] = {}
        for source_row in unresolved(queue):
            if not _needs_submission(source_row):
                continue
            raw_key = source_row.get("teller_key")
            if not isinstance(raw_key, list) or not all(isinstance(one, str)
                                                        for one in raw_key):
                continue
            teller_key = tuple(raw_key)
            existing = self._records(key=teller_key)
            for one in existing:
                told_by_key[tuple(getattr(one, "key", ()))] = one
            if existing:
                continue
            source = str(source_row.get("source_key")
                         or str(source_row.get("key") or "").rsplit(":", 1)[0])
            names = [str(one) for one in source_row.get("recipients") or () if one]
            fields = self._source_fields(source_row)
            try:
                made = self.comms.tell(
                    MODULE, SENDER, teller_key, names, str(source_row.get("text") or ""),
                    to_queue_owner=True, split=True, retry_reserved=True,
                    fields={"repo": self.repo, "source_key": source,
                            "about": str(source_row.get("about") or "notice"), **fields},
                    why_nobody=str(source_row.get("why_nobody") or ""))
            except UnfencedTest:
                raise
            except Exception:  # the same local source remains for the next pass
                continue
            told_by_key[tuple(getattr(made, "key", teller_key))] = made
        try:
            retried = self.comms.retry_told(MODULE, prefix=("lander", self.repo),
                                             recheck=reread)
        except UnfencedTest:
            raise
        except Exception:  # a timer or later lander pass gets another chance
            retried = ()
        for one in retried:
            told_by_key[tuple(getattr(one, "key", ()))] = one
        for one in self._records(prefix=("lander", self.repo)):
            told_by_key[tuple(getattr(one, "key", ()))] = one
        written: list[dict] = []
        for one in told_by_key.values():
            source = str(getattr(one, "fields", {}).get("source_key") or "")
            about = str(getattr(one, "fields", {}).get("about") or "notice")
            if not source:
                continue
            fields = {name: value for name, value in getattr(one, "fields", {}).items()
                      if name not in ("repo", "source_key", "about")}
            reconciled = self.reconcile(one, about=about, key=source,
                                        text=str(getattr(one, "text", "")),
                                        fields=fields)
            written.extend(reconciled)
            if getattr(one, "sends", ()):
                written.extend(self._record_owed(
                    _waits_for_submission, f"{source}:owner", None, about,
                    str(getattr(one, "text", "")), "reconciled", owner=True,
                    teller_key=list(getattr(one, "key", self.key(source))),
                    source_key=source, why="the shared teller holds the result",
                    **fields))
        return written

    def _records(self, *, key=None, prefix=None) -> tuple:
        """The shared teller records selected by `key` or `prefix`, or none when an
        older optional comms interface cannot read them."""
        read = getattr(self.comms, "told_records", None)
        if read is None:
            return ()
        try:
            return tuple(read(MODULE, **({"key": key} if key is not None
                                         else {"prefix": prefix})))
        except UnfencedTest:
            raise
        except Exception:  # the local source remains visible for a later pass
            return ()

    @staticmethod
    def _source_fields(record: dict) -> dict:
        """The caller fields retained on a local source row."""
        local = {"event", "at", "key", "to", "about", "text", "delivery", "owner",
                 "retryable", "why", "message_id", "teller_key", "teller_try",
                 "source_key", "recipients", "why_nobody", "unsubmitted"}
        return {name: value for name, value in record.items() if name not in local}

    def key(self, source: str) -> tuple[str, str, str]:
        """The bounded shared-teller key derived from a repo queue notice key."""
        digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
        return ("lander", self.repo, digest)

    def reconcile(self, told, *, about: str, key: str, text: str, fields: dict,
                  why_nobody: str = "") -> list[dict]:
        """Append each new per-recipient result in shared `told` to the repo queue."""
        owner = self.queue_owner()
        written: list[dict] = []
        sends = tuple(getattr(told, "sends", ()) or ())
        if not sends:
            local = f"{key}:owner"
            delivery = NOT_SENT if getattr(told, "state", "trying") == "trying" else NOBODY
            why = getattr(told, "why", "") or why_nobody or "no recipient resolved"
            return self._record_owed(
                _new_result(delivery, 0, why), local, None, about, text, delivery,
                owner=True, retryable=getattr(told, "state", "") == "trying",
                teller_try=0, why=why,
                teller_key=list(getattr(told, "key", self.key(key))),
                source_key=key, **fields)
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
                shortest = fields.get("short_notice")
                if shortest and name_delivery == REFUSED:
                    written.extend(self.retry_short(
                        local, name, about, key, shortest, why,
                        owner=bool(owner and name == owner), fields=fields))
                    continue
                written.extend(self._record_owed(
                    _new_result(name_delivery, attempt, why), local, name, about, text,
                    name_delivery, owner=bool(owner and name == owner),
                    retryable=state in ("trying", "sending"), teller_try=attempt,
                    teller_key=list(getattr(told, "key", self.key(key))), why=why,
                    message_id=message_id, source_key=key, **fields))
        return written

    def retry_short(self, local: str, name: str, about: str, key: str, text: str,
                    why: str, *, owner: bool, fields: dict) -> list[dict]:
        """Try a refused notice once with only its file pointer and record the result."""
        retry_key = ("lander-short", *self.key(local)[1:])
        newest = self.record_of(local) or {}
        if newest.get("teller_key") == list(retry_key) or newest.get("delivery") == DROPPED:
            return []
        try:
            told = self.comms.tell(
                MODULE, SENDER, retry_key, [name], text, split=True,
                expires="never" if owner else None)
        except UnfencedTest:
            raise
        except Exception as exc:  # the short send's failure belongs in the queue
            delivery, detail, message_id = REFUSED, str(exc) or type(exc).__name__, None
        else:
            send = next(iter(getattr(told, "sends", ()) or ()), None)
            message_id = getattr(send, "message_id", None)
            delivery = str((getattr(send, "deliveries", {}) or {}).get(name) or
                           ("sent" if message_id else REFUSED))
            detail = getattr(send, "why", "") or getattr(told, "why", "")
        if not message_id:
            delivery = REFUSED
            detail = f"short notice failed ({detail or 'no delivery'}); first refusal: {why}"
        return self._record_owed(
            _new_result(delivery, 1, detail), local, name, about, text, delivery,
            owner=owner, retryable=False, teller_try=1, teller_key=list(retry_key),
            source_key=key, why=detail, message_id=message_id, **fields)

    def record(self, key: str, to: str | None, about: str, text: str, delivery: str,
               **fields) -> dict:
        """Append the row of one send as given; the row as written."""
        return self._wrote(queue_file.append(
            self.repo, self._row(key, to, about, text, delivery, fields), self.env))

    def _record_owed(self, owed: Callable[[dict | None], bool], key: str, to: str | None,
                     about: str, text: str, delivery: str, **fields) -> list[dict]:
        """Append the row of one result if `owed` says the newest row of `key` still
        lacks it, asked first of `record_of`, then again under the queue file's lock, so
        that a row another process wrote in between is seen; the row as written, or
        nothing."""
        if not owed(self.record_of(key)):
            return []
        with queue_file.appending(self.repo, self.env) as (queue, add):
            if not owed(_newest_of(queue, key)):
                return []
            written = add(self._row(key, to, about, text, delivery, fields))
        return [self._wrote(written)]

    @staticmethod
    def _row(key: str, to: str | None, about: str, text: str, delivery: str,
             fields: dict) -> dict:
        return {"event": queue_file.TOLD, "key": key, "to": to, "about": about,
                "text": text, "delivery": delivery,
                **{name: value for name, value in fields.items() if value is not None}}

    def _wrote(self, written: dict) -> dict:
        """Keep `written` as its key's newest row while `retry` runs, and say a send
        that reached nobody."""
        if self._kept_newest is not None:
            self._kept_newest[str(written.get("key"))] = written
        if written["delivery"] in NOT_DELIVERED:
            self.say(f"lander of {self.repo}: {written['about']} to "
                     f"{written['to'] or 'nobody'}: {written['delivery']}"
                     + (f" ({written['why']})" if written.get("why") else ""))
        return written


__all__ = ["MODULE", "SENDER", "UNSENT_S", "OFFLINE", "UNSENT", "REFUSED", "ERROR",
           "NOBODY", "DROPPED", "NOT_SENT", "NOT_DELIVERED", "IGNORED", "HELD", "LOAD",
           "OWNER_INTERFACE", "HEADS_UP_INTERFACE",
           "comms_api", "comms_at", "handover", "legacy_sources", "message_of", "source_line",
           "unresolved", "unresolved_rows", "sends_of",
           "trying", "Teller"]
