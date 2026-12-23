"""Stand-ins for what the operator's messages go through: a clock, comms' teller and its
ring, and rows approved through services' own API."""

from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace

from fake_units import Unit
from services_kit import add, written

from moxi_services import approvals, store

#: 2026-11-08 12:00 UTC.
T0 = 1793966400.0


class Clock:
    """The store's clock, set by the test."""

    def __init__(self, at: float = T0):
        self.at = at

    def __call__(self) -> float:
        return self.at

    def advance(self, seconds: float) -> None:
        self.at += seconds


@dataclass
class FakeTeller:
    """comms' teller as services' messages use it: each key is sent once, however often
    it is told; `answer` is the state a new key's record takes (`sent`, `trying`,
    `incomplete`, `nobody`, or `unknown`, a send that may have gone), `raises` makes
    each `tell` raise, and `rings` is the queue of the ring's answers (`rung` once it is
    empty)."""

    answer: str = "sent"
    raises: Exception | None = None
    records: dict = field(default_factory=dict)
    calls: list = field(default_factory=list)
    rings: list = field(default_factory=list)
    rung: list = field(default_factory=list)
    retried: list = field(default_factory=list)

    def tell(self, module, name, *, key, to, text, heads_up=None, expires=None,
             dry_run=False):
        self.calls.append(("tell", tuple(key), tuple(to), text))
        if self.raises is not None:
            raise self.raises
        key = tuple(key)
        if key not in self.records:
            state = "incomplete" if self.answer == "unknown" else self.answer
            sends = (SimpleNamespace(state="unknown"),) if self.answer == "unknown" else (
                SimpleNamespace(state="sent"),) if self.answer == "sent" else ()
            self.records[key] = SimpleNamespace(key=key, state=state, sends=sends,
                                                to=tuple(to), text=text)
        return self.records[key]

    def told_records(self, name, *, key=None, prefix=None):
        if key is not None:
            found = self.records.get(tuple(key))
            return [] if found is None else [found]
        return [r for k, r in self.records.items()
                if prefix is None or k[:len(prefix)] == tuple(prefix)]

    def retry_told(self, module, *, prefix=None):
        self.retried.append(tuple(prefix or ()))

    def ring_chat(self, *, by, what):
        self.rung.append(what)
        if self.rings:
            state = self.rings.pop(0)
        else:
            state = "rung"
        if isinstance(state, tuple):
            state, wait = state
        else:
            wait = None
        return SimpleNamespace(state=state, wait_s=wait, why=None)

    def end(self, key, state="incomplete"):
        """The teller's try of `key` ends with nothing posted."""
        self.records[tuple(key)].state = state

    def mails(self, to: str = "claude-app") -> list:
        """The keys actually sent to `to`."""
        return [k for k, r in self.records.items() if to in r.to and (
            r.state == "sent" or any(s.state == "unknown" for s in r.sends))]

    def queue_owner(self):
        return "fleet-helper"


def a_timer(fake, name: str = "nightly", *, on: bool = True, **fields):
    """A written timer row, its unit there."""
    row = add(**written(name, kind="timer", every="30m", enabled=on, **fields))
    fake.written[name] = Unit("timer", enabled=on)
    return row


def approve(row, *, on: bool = True) -> None:
    """The operator's approval of `row` as it stands, recorded through services' API,
    in use when `on`."""
    digest = approvals.read_digest(row)
    assert digest.value is not None, digest.problem
    approvals.record(row, digest.value, way="terminal", pointer=None,
                     by=approvals.BY_PERSON, used_by=approvals.BY_PERSON if on else None,
                     block=digest.block)


def owed() -> list[store.Message]:
    return [m for m in store.read_messages() if m.state == "owed"]


def unheard() -> list[store.Message]:
    return [m for m in store.read_messages() if m.state in ("owed", "mailed")]
