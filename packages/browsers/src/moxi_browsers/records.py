"""The records browsers keeps in its state: an open's record and the audit's lines.

An `OpenRecord` is what `locks/<name>.json` holds for one open of a profile: its
generation, its phase, the processes it started and who owns it. An `AuditLine` is one
line of `audit.jsonl`; a person act's line keeps its `Approval`, the person's words and
where they said them. Each record turns into a JSON-ready dict with `to_dict` and back
with `from_dict`, which refuses a record that doesn't hold to its shape with
`RecordError`, so a damaged record is never taken as a good one. Stored stamps are UTC,
written by `stamp`. Nothing here reads or writes a file.
"""

from __future__ import annotations

import datetime as _dt
import json
import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from moxi.proc import ProcId

#: The version of the records' shape, each record's `v`; a record of another refuses.
VERSION = 1
#: An open's phases, in their order.
PHASES = ("opening", "live", "closing")
#: Who owns an open: an agent's session, or the person.
OWNER_KINDS = ("agent", "person")
#: The acts an audit line records.
ACTS = frozenset({
    "clear",
    "close",
    "hold",
    "navigate",
    "open",
    "record-network",
    "recover",
    "register",
    "repair",
    "retire",
    "shim",
})
#: What came of an act. A request for a person act, a refusal of one and a stale one are
#: refusals.
RESULTS = ("done", "refused")
#: An audit line's `by` for the person at their own terminal, and for a caller that
#: can't be placed; any other `by` is an agent's comms name.
PERSON = "person"
UNKNOWN = "unknown"
#: How a person act was approved: the person's own command at their own terminal, or
#: the person's yes to an agent's request.
APPROVAL_KINDS = ("request", "terminal")


class RecordError(ValueError):
    """A stored record that doesn't hold to its shape. Its text names what is wrong."""


def stamp(at: float) -> str:
    """The UTC stamp a record stores for the moment `at`, seconds since the epoch."""
    moment = _dt.datetime.fromtimestamp(at, _dt.UTC)
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")  # noqa: MX7 -- a stored stamp


def stamp_seconds(text: str) -> float:
    """The moment a stored stamp names, in seconds since the epoch. Raises `RecordError`
    for text that is not a UTC stamp."""
    if not isinstance(text, str) or not text.endswith("Z"):
        raise RecordError(f"{text!r} is not a UTC stamp")
    try:
        return _dt.datetime.fromisoformat(text[:-1] + "+00:00").timestamp()
    except ValueError:
        raise RecordError(f"{text!r} is not a UTC stamp") from None


# -- processes -----------------------------------------------------------------------------

def proc_dict(proc: ProcId | None) -> dict | None:
    """A process as a record stores it: its pid and start time."""
    return None if proc is None else {"pid": proc.pid, "started": proc.started}


def proc_from(value, where: str) -> ProcId | None:
    """The process a record stores at `where`, or None for none."""
    if value is None:
        return None
    if not isinstance(value, Mapping) or set(value) != {"pid", "started"}:
        raise RecordError(f"{where} is not a process: {value!r}")
    pid, started = value["pid"], value["started"]
    if (not _whole(pid) or pid <= 0 or isinstance(started, bool)
            or not isinstance(started, (int, float)) or not math.isfinite(started)):
        raise RecordError(f"{where} is not a process: {value!r}")
    return ProcId(pid, float(started))


# -- an open -------------------------------------------------------------------------------

@dataclass(frozen=True)
class Owner:
    """Who an open belongs to. An agent's open names the session turns found, its
    harness, its comms name and its process; the person's open names none of them."""

    kind: str
    session: str = ""
    harness: str = ""
    comms: str = ""
    session_proc: ProcId | None = None

    def __post_init__(self):
        if self.kind not in OWNER_KINDS:
            raise RecordError(f"owner kind {self.kind!r} is not one of "
                              f"{', '.join(OWNER_KINDS)}")
        if self.kind == "agent" and not (self.session and self.session_proc):
            raise RecordError("an agent's open names its session and the session's "
                              "process")
        if self.kind == "person" and (self.session or self.harness or self.comms
                                      or self.session_proc):
            raise RecordError("the person's open names no session")

    def to_dict(self) -> dict:
        return {"kind": self.kind, "session": self.session, "harness": self.harness,
                "comms": self.comms, "session_proc": proc_dict(self.session_proc)}

    @classmethod
    def from_dict(cls, value) -> Owner:
        fields = _fields(value, "owner", {"kind", "session", "harness", "comms",
                                          "session_proc"})
        return cls(kind=_text(fields, "kind", "owner"),
                   session=_text(fields, "session", "owner"),
                   harness=_text(fields, "harness", "owner"),
                   comms=_text(fields, "comms", "owner"),
                   session_proc=proc_from(fields["session_proc"], "owner.session_proc"))


@dataclass(frozen=True)
class Display:
    """The display an open's browser runs on: the provider that made it, the process
    that serves it (none for one the provider keeps without a process of its own), and
    its resources by name, such as a display number or a private access file."""

    provider: str
    proc: ProcId | None = None
    resources: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self):
        if not self.provider:
            raise RecordError("a display names its provider")
        if not all(isinstance(k, str) and isinstance(v, str)
                   for k, v in self.resources.items()):
            raise RecordError("a display's resources are names and strings")
        object.__setattr__(self, "resources", MappingProxyType(dict(self.resources)))

    def to_dict(self) -> dict:
        return {"provider": self.provider, "proc": proc_dict(self.proc),
                "resources": dict(self.resources)}

    @classmethod
    def from_dict(cls, value) -> Display:
        fields = _fields(value, "display", {"provider", "proc", "resources"})
        resources = fields["resources"]
        if not isinstance(resources, Mapping):
            raise RecordError(f"display.resources is not a table: {resources!r}")
        return cls(provider=_text(fields, "provider", "display"),
                   proc=proc_from(fields["proc"], "display.proc"), resources=resources)


@dataclass(frozen=True)
class OpenRecord:
    """One open of a profile, as `locks/<name>.json` holds it.

    `generation` names this open among every open of the profile. `command` is the verb's
    process that started it; `supervisor` and `browser` stay None until each has
    started, and `display` for the person's open, which uses their own screen.
    `endpoint` is the browser's DevTools address once it is live, "" before and for the
    person's open. `opened_at` and `live_at` are stamps; `live_at` is "" until live."""

    profile: str
    generation: str
    phase: str
    command: ProcId
    owner: Owner
    opened_at: str
    supervisor: ProcId | None = None
    browser: ProcId | None = None
    display: Display | None = None
    endpoint: str = ""
    live_at: str = ""

    def __post_init__(self):
        if not self.profile or not self.generation:
            raise RecordError("an open names its profile and its generation")
        if self.phase not in PHASES:
            raise RecordError(f"phase {self.phase!r} is not one of {', '.join(PHASES)}")
        stamp_seconds(self.opened_at)
        if self.live_at:
            stamp_seconds(self.live_at)
        if self.phase != "opening" and not self.live_at:
            raise RecordError(f"an open in phase {self.phase} has no live_at")
        if self.owner.kind == "person" and self.endpoint:
            raise RecordError("the person's open gives no DevTools endpoint")

    def to_dict(self) -> dict:
        return {
            "v": VERSION,
            "profile": self.profile,
            "generation": self.generation,
            "phase": self.phase,
            "command": proc_dict(self.command),
            "owner": self.owner.to_dict(),
            "opened_at": self.opened_at,
            "supervisor": proc_dict(self.supervisor),
            "browser": proc_dict(self.browser),
            "display": None if self.display is None else self.display.to_dict(),
            "endpoint": self.endpoint,
            "live_at": self.live_at,
        }

    @classmethod
    def from_dict(cls, value) -> OpenRecord:
        fields = _fields(value, "open record", {
            "v", "profile", "generation", "phase", "command", "owner", "opened_at",
            "supervisor", "browser", "display", "endpoint", "live_at"})
        _version(fields, "open record")
        command = proc_from(fields["command"], "command")
        if command is None:
            raise RecordError("an open names the command that started it")
        display = fields["display"]
        return cls(
            profile=_text(fields, "profile", "open record"),
            generation=_text(fields, "generation", "open record"),
            phase=_text(fields, "phase", "open record"),
            command=command,
            owner=Owner.from_dict(fields["owner"]),
            opened_at=_text(fields, "opened_at", "open record"),
            supervisor=proc_from(fields["supervisor"], "supervisor"),
            browser=proc_from(fields["browser"], "browser"),
            display=None if display is None else Display.from_dict(display),
            endpoint=_text(fields, "endpoint", "open record"),
            live_at=_text(fields, "live_at", "open record"),
        )


# -- an approval and an audit line ---------------------------------------------------------

@dataclass(frozen=True)
class Approval:
    """The person's approval of one person act, as its audit line keeps it.

    For the person's own command at their own terminal (`terminal`), `command` is the
    command as run and `pointer` is `terminal:<host>@<UTC stamp>`. For a yes to an
    agent's request (`request`), `request` is its ID, `words` the person's answer,
    `pointer` where they gave it (a message id, a session or a terminal pointer),
    `answered_by` who answered and `answered_at` when."""

    kind: str
    pointer: str
    command: str = ""
    request: str = ""
    words: str = ""
    answered_by: str = ""
    answered_at: str = ""

    def __post_init__(self):
        if self.kind not in APPROVAL_KINDS:
            raise RecordError(f"approval kind {self.kind!r} is not one of "
                              f"{', '.join(APPROVAL_KINDS)}")
        if not self.pointer:
            raise RecordError("an approval says where it was given")
        if self.kind == "terminal":
            if not self.command or (self.request or self.words or self.answered_by
                                    or self.answered_at):
                raise RecordError("an approval at the terminal keeps the command alone")
            if not self.pointer.startswith("terminal:") or "@" not in self.pointer:
                raise RecordError(f"pointer {self.pointer!r} is not "
                                  "terminal:<host>@<UTC stamp>")
            stamp_seconds(self.pointer.rsplit("@", 1)[1])
        else:
            if self.command or not (self.request and self.words and self.answered_by
                                    and self.answered_at):
                raise RecordError("an approval of a request keeps its ID, the person's "
                                  "words, who answered and when")
            stamp_seconds(self.answered_at)

    @classmethod
    def at_terminal(cls, command: str, host: str, at: float) -> Approval:
        """The approval the person gives by running `command` at their own terminal on
        computer `host` at moment `at`."""
        pointer = f"terminal:{host}@{stamp(at)}"  # noqa: MX7 -- a stored stamp
        return cls(kind="terminal", pointer=pointer, command=command)

    def to_dict(self) -> dict:
        return {"kind": self.kind, "pointer": self.pointer, "command": self.command,
                "request": self.request, "words": self.words,
                "answered_by": self.answered_by, "answered_at": self.answered_at}

    @classmethod
    def from_dict(cls, value) -> Approval:
        names = ("kind", "pointer", "command", "request", "words", "answered_by",
                 "answered_at")
        fields = _fields(value, "approval", set(names))
        return cls(**{name: _text(fields, name, "approval") for name in names})


@dataclass(frozen=True)
class AuditLine:
    """One line of the audit: when, who, in which session and harness, on which
    profile and URL, the act and what came of it, and the computer it ran on.

    `by` is an agent's comms name, `person` or `unknown`; `person` only with the
    approval of the person's own command, and an approved request names the agent that
    asked. `detail` holds the act's own facts, such as the holds a clear names or an
    open's generation: strings, whole numbers, true or false, or lists of strings."""

    at: str
    by: str
    act: str
    result: str
    machine: str
    session: str = ""
    harness: str = ""
    profile: str = ""
    url: str = ""
    approval: Approval | None = None
    detail: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self):
        stamp_seconds(self.at)
        if not self.by:
            raise RecordError("an audit line says who acted")
        if self.act not in ACTS:
            raise RecordError(f"act {self.act!r} is not one browsers records")
        if self.result not in RESULTS:
            raise RecordError(f"result {self.result!r} is not one of {', '.join(RESULTS)}")
        kind = None if self.approval is None else self.approval.kind
        if self.by == PERSON and kind != "terminal":
            raise RecordError("a line by the person keeps the approval of their command")
        if kind == "terminal" and self.by != PERSON:
            raise RecordError("an approval at the terminal is the person's")
        if kind == "request" and self.by in (PERSON, UNKNOWN):
            raise RecordError("an approved request names the agent that asked")
        for name, item in self.detail.items():
            if not isinstance(name, str) or not _detail_value(item):
                raise RecordError(f"detail {name!r} is not a string, a whole number, true "
                                  "or false, or a list of strings")
        object.__setattr__(self, "detail", MappingProxyType(
            {k: tuple(v) if isinstance(v, list) else v for k, v in self.detail.items()}))

    def to_dict(self) -> dict:
        return {
            "v": VERSION,
            "at": self.at,
            "by": self.by,
            "session": self.session,
            "harness": self.harness,
            "profile": self.profile,
            "url": self.url,
            "act": self.act,
            "result": self.result,
            "machine": self.machine,
            "approval": None if self.approval is None else self.approval.to_dict(),
            "detail": {k: list(v) if isinstance(v, tuple) else v
                       for k, v in self.detail.items()},
        }

    def to_line(self) -> str:
        """The line `audit.jsonl` holds: one JSON object, no newline."""
        return json.dumps(self.to_dict(), ensure_ascii=False, separators=(",", ":"))

    @classmethod
    def from_dict(cls, value) -> AuditLine:
        fields = _fields(value, "audit line", {
            "v", "at", "by", "session", "harness", "profile", "url", "act", "result",
            "machine", "approval", "detail"})
        _version(fields, "audit line")
        approval, detail = fields["approval"], fields["detail"]
        if not isinstance(detail, Mapping):
            raise RecordError(f"detail is not a table: {detail!r}")
        texts = {name: _text(fields, name, "audit line")
                 for name in ("at", "by", "session", "harness", "profile", "url", "act",
                              "result", "machine")}
        return cls(**texts, approval=None if approval is None else Approval.from_dict(approval),
                   detail=detail)

    @classmethod
    def from_line(cls, text: str) -> AuditLine:
        """The audit line `text` holds. Raises `RecordError`."""
        try:
            value = json.loads(text)
        except ValueError as exc:
            raise RecordError(f"the line is not JSON: {exc}") from None
        return cls.from_dict(value)


# -- reading -------------------------------------------------------------------------------

def _whole(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _detail_value(value) -> bool:
    if isinstance(value, (list, tuple)):
        return all(isinstance(item, str) for item in value)
    return isinstance(value, (str, bool)) or _whole(value)


def _fields(value, what: str, names: set) -> Mapping:
    if not isinstance(value, Mapping):
        raise RecordError(f"the {what} is not a table: {value!r}")
    missing, extra = sorted(names - set(value)), sorted(set(value) - names)
    if missing:
        raise RecordError(f"the {what} has no {missing[0]}")
    if extra:
        raise RecordError(f"the {what} holds {extra[0]!r}, which it never holds")
    return value


def _text(fields: Mapping, name: str, what: str) -> str:
    value = fields[name]
    if not isinstance(value, str):
        raise RecordError(f"the {what}'s {name} is not a string: {value!r}")
    return value


def _version(fields: Mapping, what: str) -> None:
    if fields["v"] != VERSION or not _whole(fields["v"]):
        raise RecordError(f"the {what} is of version {fields['v']!r}; this browsers reads "
                          f"version {VERSION}")


__all__ = [
    "ACTS",
    "APPROVAL_KINDS",
    "Approval",
    "AuditLine",
    "Display",
    "OWNER_KINDS",
    "OpenRecord",
    "Owner",
    "PERSON",
    "PHASES",
    "RESULTS",
    "RecordError",
    "UNKNOWN",
    "VERSION",
    "proc_dict",
    "proc_from",
    "stamp",
    "stamp_seconds",
]
