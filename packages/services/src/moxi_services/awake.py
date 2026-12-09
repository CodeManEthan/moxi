"""The awake rule: every doctor alert reaches a reader who is awake now.

The queue owner is reached when the owner's send under the alert's key posted (`sent`)
with the owner's delivery `live` or `unchecked`. Every other outcome is not reached, and
its word is kept as the reason: posted but unread (`held-cold`, `unbound`, `waiting`,
`held-flag`, `operator`), not posted (`trying`, `refused`, `error`, `unsent`, a key that
reads `nobody` or `incomplete`), may have posted (`unknown`), or a `tell` that raised.

For an alert not reached, in the same pass:

1. The copy: the alert's text, told under services' reserved name to comms' connector
   identity (`[connector] identity`, read through the core's config) under the alert's
   key plus `("awake",)`, with no heads-up. The connector's `check_messages` reads that
   identity's mail.
2. The ring: one `ring_chat` per pass for every alert owed one, with `MAIL_LINE` when
   every owed copy reads `sent`, else `NOBODY_LINE`. A `too-soon` answer with a wait of
   at most `WAIT_MAX_S` is waited out and rung once more; a longer wait or `failed` leaves
   the ring owed to the next pass.
3. The reader, kept per key: `owner` (reached), `operator` (rung), `operator-mail` (the
   copy posted and no ring rang: ringing is off, or `OWED_S` passed), `pending` (the ring
   still owed), `not-owed` (a message of cleared lines only that didn't reach the owner),
   `nobody` (`OWED_S` passed with no ring and no copy posted).

Every pass applies the rule again to each alert key of the last `OWED_S` whose reader is
not final, so a pass that died between its tell and the copy is finished by the next, and
a key that has since posted to a live owner reads `owner` with no copy. A key whose digest
already has a key that reached the operator gets no copy and no ring of its own.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from types import SimpleNamespace

from moxi import files
from moxi.config import ConfigError

from .rows import MODULE

#: The owner's delivery words that count as read.
REACHED_DELIVERIES = ("live", "unchecked")
#: The last segment of a copy's key.
COPY_TAIL = "awake"
#: How long after a key's first try its ring stays owed.
OWED_S = 24 * 3600.0
#: How long a final reader is kept in the record after its key's first try.
KEEP_S = 2 * OWED_S
#: The longest `too-soon` wait a pass waits out before it rings once more.
WAIT_MAX_S = 65.0
#: The ring's line when every owed copy posted.
MAIL_LINE = "a doctor alert its owner has not read is in your comms mail (check_messages)"
#: The ring's line otherwise.
NOBODY_LINE = "a doctor alert reached no one; run moxi doctor on your machines to see it"
#: Every reader a key may have.
READERS = ("owner", "operator", "operator-mail", "pending", "not-owed", "nobody")
#: The readers the rule is done with.
FINAL = frozenset({"owner", "operator", "operator-mail", "not-owed", "nobody"})
#: The readers that are the operator.
OPERATOR = frozenset({"operator", "operator-mail"})


def iso(epoch: float) -> str:
    """Epoch seconds as ISO 8601 UTC, to the second."""
    return datetime.fromtimestamp(epoch, UTC).isoformat(timespec="seconds").replace(
        "+00:00", "Z")


def _epoch(text: str) -> float:
    return datetime.fromisoformat(text).timestamp()


def reached(told, owner: str) -> bool:
    """True when the owner read a key's send: it reads `sent` and the owner's delivery
    in the posted send is `live` or `unchecked`."""
    if told is None or told.state != "sent":
        return False
    return any(send.deliveries.get(owner) in REACHED_DELIVERIES for send in told.sends)


def would_post(told) -> bool:
    """True for a dry run's record of a new key whose send to the owner would post: a
    dry run posts nothing, so whether the owner reads it is not known."""
    return told is not None and told.state == "would-send" and any(
        send.state == "would-send" for send in getattr(told, "sends", ()) or ())


def why_not(told, owner: str) -> str:
    """Why a key's send didn't reach the owner, in comms' own words."""
    if told is None:
        return "no send was recorded"
    if told.state == "raised":
        return f"the tell raised: {told.why}"
    sends = tuple(getattr(told, "sends", ()) or ())
    if any(send.state == "unknown" for send in sends):
        return "unknown"
    if told.state == "sent":
        words = sorted({str(send.deliveries.get(owner)) for send in sends
                        if send.deliveries.get(owner)})
        return ", ".join(words) or "sent, with no delivery to the owner"
    codes = sorted({str(code) for send in sends for code in
                    (getattr(send, "code", None), send.state if send.state not in (
                        told.state, "sent") else None) if code})
    return f"{told.state} ({', '.join(codes)})" if codes else str(told.state)


def cleared_only(text: str) -> bool:
    """True for a message whose only section is its cleared lines."""
    titles = [line for line in text.splitlines()[1:] if line and not line.startswith(" ")]
    return titles == ["cleared:"]


def _text(entry: Mapping, name: str) -> str | None:
    value = entry.get(name)
    return None if value is None else str(value)


@dataclass(frozen=True)
class Reader:
    """One alert key's reader as the record keeps it: the key, its first try, the
    reader and why the owner wasn't reached, the copy's state (`copy_of` names the key
    whose copy it shares), and the ring's last answer, its time and its count."""

    key: tuple[str, ...]
    first_at: str
    reader: str = "pending"
    why: str = ""
    copy: str | None = None
    copy_of: str | None = None
    ring: str | None = None
    ring_why: str | None = None
    ring_at: str | None = None
    rings: int = 0

    @property
    def final(self) -> bool:
        """True when the rule is done with the key."""
        return self.reader in FINAL

    def as_dict(self) -> dict:
        """The fields, as the record holds them."""
        return {"key": list(self.key), "first_at": self.first_at, "reader": self.reader,
                "why": self.why, "copy": self.copy, "copy_of": self.copy_of,
                "ring": self.ring, "ring_why": self.ring_why, "ring_at": self.ring_at,
                "rings": self.rings}

    @staticmethod
    def of(entry: Mapping) -> Reader:
        """The reader a record's entry holds; raises `KeyError`, `TypeError` or
        `ValueError` for one that doesn't read."""
        key = tuple(str(part) for part in entry["key"])
        reader = str(entry.get("reader", "pending"))
        if not key or reader not in READERS:
            raise ValueError(f"not a reader: {entry!r}")
        _epoch(str(entry["first_at"]))
        return Reader(key, str(entry["first_at"]), reader, str(entry.get("why", "")),
                      *(_text(entry, name) for name in (
                          "copy", "copy_of", "ring", "ring_why", "ring_at")),
                      rings=int(entry.get("rings", 0)))


@dataclass(frozen=True)
class Ring:
    """The last ring's answer: its state, why, the wait it named, and when."""

    state: str
    at: str
    why: str | None = None
    wait_s: float | None = None

    def as_dict(self) -> dict:
        """The fields, as the record holds them."""
        return {"state": self.state, "at": self.at, "why": self.why, "wait_s": self.wait_s}

    @staticmethod
    def of(entry: Mapping | None) -> Ring | None:
        """The ring a record's entry holds, or None for none or one that doesn't read."""
        if not isinstance(entry, Mapping):
            return None
        try:
            _epoch(str(entry["at"]))
            wait = entry.get("wait_s")
            why = entry.get("why")
            return Ring(str(entry["state"]), str(entry["at"]),
                        None if why is None else str(why),
                        None if wait is None else float(wait))
        except (KeyError, TypeError, ValueError):
            return None


def readers_of(entries: object) -> dict[tuple[str, ...], Reader]:
    """The readers a record's list holds, leaving out an entry that doesn't read."""
    found: dict[tuple[str, ...], Reader] = {}
    for entry in entries if isinstance(entries, list) else ():
        try:
            reader = Reader.of(entry)
        except (KeyError, TypeError, ValueError):
            continue
        found[reader.key] = reader
    return found


def connector_identity() -> str:
    """comms' connector identity (`[connector] identity`), through the core's config read
    of comms' declared setting. Raises `LookupError` when comms doesn't load and
    `moxi.config.ConfigError` when its config doesn't read."""
    from moxi import config, modules

    found = modules.load("comms")
    if not found.ok:
        raise LookupError(f"comms is {found.state}: {found.reason}")
    return str(config.load("comms", config.schema_for(found))["connector.identity"])


def _first_at(told, fallback: str) -> str:
    when = getattr(told, "first_at", None)
    if isinstance(when, datetime):
        return iso(when.timestamp())
    return fallback


def _copy_key(key: tuple[str, ...]) -> tuple[str, ...]:
    return (*key, COPY_TAIL)


@dataclass
class Applied:
    """What the rule did in a pass: each key's reader, the last ring, the keys that
    newly read `nobody`, and what it said."""

    readers: dict[tuple[str, ...], Reader]
    ring: Ring | None
    nobody: list[Reader]


def _is_alert_key(key: tuple[str, ...], head: tuple[str, ...]) -> bool:
    return len(key) == 4 and key[:len(head)] == head and key[3].startswith("try-")


def _copy(comms, key, text: str, identity: str | None, why_no_identity: str) -> tuple[str, str]:
    """Tell the copy; its state, and why when it couldn't be told."""
    if identity is None:
        return "not-told", why_no_identity
    try:
        told = comms.tell(MODULE, MODULE, key=_copy_key(key), to=(identity,), text=text)
    except (OSError, ValueError, files.LockTimeout) as exc:
        return "raised", str(exc)
    return str(told.state), str(getattr(told, "why", "") or "")


def _ring(comms, line: str, *, sleep) -> tuple[object, int]:
    """Ring once, and once more after a `too-soon` wait of at most `WAIT_MAX_S`."""
    rings = 0
    answer = None
    for _ in range(2):
        rings += 1
        try:
            answer = comms.ring_chat(by=MODULE, what=line)
        except (OSError, ValueError) as exc:
            return SimpleNamespace(state="failed", why=str(exc), wait_s=None), rings
        wait = getattr(answer, "wait_s", None)
        if answer.state != "too-soon" or wait is None or wait > WAIT_MAX_S:
            break
        sleep(max(0.0, float(wait)))
    return answer, rings


def apply(comms, owner: str, *, readers: Mapping[tuple[str, ...], Reader],
          told_now: Iterable[tuple[tuple[str, ...], object]], texts: Mapping[str, str],
          head: tuple[str, ...], now: float, dry_run: bool, say: Callable[[str], None],
          identity: Callable[[], str] = connector_identity,
          sleep: Callable[[float], None] = time.sleep, last_ring: Ring | None = None
          ) -> Applied:
    """Apply the rule to every alert key of the last `OWED_S` whose reader is not final:
    the teller's keys under `head`, this pass's tells (`told_now`, key and record, a
    `tell` that raised included) and the record's `readers`. `texts` gives an alert's
    text by its digest when the teller holds none. A dry run sends no copy and rings
    nothing, and says which keys would be owed one."""
    told_by_key: dict[tuple[str, ...], object] = {}
    copies: dict[tuple[str, ...], object] = {}
    try:
        held = comms.told_records(MODULE, prefix=head)
    except OSError as exc:
        say(f"comms' record of the alerts could not be read: {exc}")
        held = ()
    for told in held:
        key = tuple(told.key)
        if _is_alert_key(key, head):
            told_by_key[key] = told
        elif len(key) == 5 and key[-1] == COPY_TAIL:
            copies[key[:-1]] = told
    for key, told in told_now:
        told_by_key[tuple(key)] = told
    out = dict(readers)
    for key, told in told_by_key.items():
        if key not in out:
            first = _first_at(told, iso(now))
            if now - _epoch(first) <= OWED_S:
                out[key] = Reader(key, first)
    keys = sorted((key for key, reader in out.items() if not reader.final),
                  key=lambda key: (key[:3], int(key[3][4:]) if key[3][4:].isdigit() else 0))
    try:
        found_identity, why_no_identity = identity(), ""
    except (ConfigError, LookupError, OSError, ValueError) as exc:
        found_identity, why_no_identity = None, f"comms' connector identity: {exc}"
    owed: list[tuple[str, ...]] = []
    nobody: list[Reader] = []
    for key in keys:
        reader = out[key]
        told = told_by_key.get(key)
        text = str(getattr(told, "text", "") or texts.get(key[2], ""))
        if reached(told, owner):
            out[key] = replace(reader, reader="owner", why="")
            continue
        why = why_not(told, owner)
        sibling = next((other for other in out.values() if other.key != key
                        and other.key[:3] == key[:3] and other.reader in OPERATOR), None)
        if sibling is not None:
            out[key] = replace(reader, reader=sibling.reader, why=why,
                               copy_of=sibling.key[3])
            continue
        if text and cleared_only(text):
            out[key] = replace(reader, reader="not-owed", why=why)
            continue
        shared = next((other for other in out.values() if other.key != key
                       and other.key[:3] == key[:3] and other.copy == "sent"), None)
        copy = reader.copy
        copy_of = reader.copy_of
        if shared is not None:
            copy, copy_of = shared.copy, shared.key[3]
        elif dry_run:
            unless = (f" if {owner} doesn't read it (a dry run can't see that)"
                      if would_post(told) else "")
            say(f"would copy {'/'.join(key)} to the connector identity and ring the "
                f"chat{unless}")
        elif key in copies and copies[key].state == "sent":
            copy = "sent"
        else:
            copy, copy_why = _copy(comms, key, text, found_identity, why_no_identity)
            if copy_why:
                why = f"{why}; copy {copy}: {copy_why}"
        reader = out[key] = replace(reader, why=why, copy=copy, copy_of=copy_of)
        if now - _epoch(reader.first_at) > OWED_S:
            final = "operator-mail" if copy == "sent" else "nobody"
            out[key] = replace(reader, reader=final)
            if final == "nobody":
                nobody.append(out[key])
            continue
        owed.append(key)
    ring = last_ring
    if owed and not dry_run:
        line = MAIL_LINE if all(out[key].copy == "sent" for key in owed) else NOBODY_LINE
        answer, rings = _ring(comms, line, sleep=sleep)
        ring = Ring(str(answer.state), iso(now), getattr(answer, "why", None),
                    getattr(answer, "wait_s", None))
        for key in owed:
            reader = replace(out[key], ring=ring.state, ring_why=ring.why, ring_at=ring.at,
                             rings=out[key].rings + rings)
            if ring.state == "rung":
                reader = replace(reader, reader="operator")
            elif ring.state == "off" and reader.copy == "sent":
                reader = replace(reader, reader="operator-mail")
            out[key] = reader
    kept = {key: reader for key, reader in out.items()
            if not reader.final or now - _epoch(reader.first_at) <= KEEP_S}
    return Applied(kept, ring, nobody)


__all__ = [
    "Applied",
    "COPY_TAIL",
    "FINAL",
    "KEEP_S",
    "MAIL_LINE",
    "NOBODY_LINE",
    "OPERATOR",
    "OWED_S",
    "READERS",
    "REACHED_DELIVERIES",
    "Reader",
    "Ring",
    "WAIT_MAX_S",
    "apply",
    "cleared_only",
    "connector_identity",
    "iso",
    "reached",
    "readers_of",
    "why_not",
    "would_post",
]
