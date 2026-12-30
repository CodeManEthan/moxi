"""`moxi launcher declare`: the step an agent runs before it launches another agent.

    declare(name, owner=..., kind=..., approved=None) -> Declared

The agent about to launch answers three questions: who already owns the work (`owner`: a
live comms name, a seat, a name some launch has used, or `none`), whether the new agent
leads lasting work or does one task (`kind`: `lead` or `one-off`), and the name the
launch will take (`name`: its comms identity as `identity.shown` writes it, `name` or
`name@scope`, else the seat's name when it has no identity).

The step reads three facts of the name: its comms state, asked the way a launch's own
identity check asks it (`identity.ask`, with the name split at its `@` as comms splits
it); whether a seat of that name is in the presets file; and whether it is new, meaning
no launch row has a shown identity or a seat equal to it (`store.launched`). Then it
records the answers (`store.add_declaration`) and gives the declaration's id, the mark
`moxi launcher run --declaration ID` carries.

**The name's pattern**: while the launcher setting `declare.names` holds any patterns
(`name_patterns`), the name must match one of them. One that matches none is refused
(`NoNamePattern`), naming every pattern tried. One that a lane-opening pattern
(`<lane:new>`) matches only with a lane no seat in the presets file has is a new lane: it
is refused without `approved` (`NewLane`), whatever `declare.new_name` says, and with
one it gets the mark and a line naming the lane it opens. With the setting empty no name
is checked. A pattern `name_patterns` can't read is a `bad-config` refusal.

**A new name** is what the launcher setting `declare.new_name`, read at each run, says:
under `note` (the shipped default) it gets the mark and a `note:` line saying it has
never launched; under `approval` it gets the mark only with `approved`, a pointer to where
the name was agreed (`comms:<digits>` or `<session>@<UTC time>`), and is refused without
one. A name a launch has used needs no pointer under either value; a pointer given there
is kept and changes nothing.

**What it refuses**, recording nothing: a kind that is not `lead` or `one-off`, or a
pointer of another shape (exit 2); a name no pattern of `declare.names` matches, or a
new lane with no pointer (exit 3); a new name with no pointer under `approval` (exit 3); a
name comms says is held, reserved or retired, or is not one a launch can claim (exit 3,
as the launch would be); comms offline or giving an answer it can't read (exit 75, a
try-again, as at launch); an owner that is no live comms name, seat or launched name and
not `none` (exit 3). Without comms the name's comms state reads absent and nothing is
refused on it, and the owner test reads the seats and the launch log only.

**What it prints**: a heading with the name, the facts, the new-name note when there is
one, the pattern that admitted the name, with the lane it opens when it is a new one, an
owner line (one that says to hand the work over when the owner is running and is not the
name), the kind, the
launcher setting `declare.rules`'s lines as written under `rules:` (none when it is
empty), and last the mark. No code reads the rule lines: they are the user's own naming
rule in words, put in front of the agent as it picks a name; `declare.names` is the part
of it the step enforces.

**The allow list** (`allow`): while `allow.enabled` is on, a declaration from an agent's
process, after every test above, is recorded `listed` for a name on `allow.agents`; any
other name is recorded `asked` and its request goes to the user by the first door that
can tell them (`allow.ask`). Told, the step prints a `held:` line before the mark and
exits 0; the launch waits for the answer. With no door the row is kept `untold` with the
reason, and the step refuses `no-door` (exit 3), naming the ways left. With the list off,
or from the user's own process, `allow` stays NULL and nothing more is read.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from moxi import exit as exits

from moxi.config import ConfigError

from . import allow, catalog, first, identity, name_patterns, presets, store
from .listeners import REQUEST_ENV

#: The owner answer that names no one.
NO_OWNER = "none"
#: The comms states that make an owner a comms name: running, or standing and not bound.
OWNER_STATES = ("held", "standing")
#: How the name's comms state reads when comms was not asked.
ABSENT = "absent"
#: The values of `declare.new_name`: give a new name the mark with a note, or ask for
#: `--approved`.
NOTE, APPROVAL = "note", "approval"
#: The shapes of an `--approved` pointer: a comms message, or a session at a UTC time.
POINTER = re.compile(r"comms:\d+|[^\s@]+@\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?Z")
#: How the pointer is written, in a refusal.
POINTER_SHAPE = "comms:<id> or <session>@<UTC time>"


class BadKind(catalog.BadValue):
    """A kind other than `lead` or `one-off`."""

    def __init__(self, kind: str):
        super().__init__("kind", f"--kind {kind!r} is not a kind a declaration takes",
                         "give --kind lead or --kind one-off")


class BadPointer(catalog.BadValue):
    """An `--approved` pointer of neither shape."""

    def __init__(self, approved: str):
        super().__init__("approved", f"--approved {approved!r} is not a pointer",
                         f"give --approved {POINTER_SHAPE}, e.g. comms:4521 or "
                         "planner@2026-11-26T14:05Z")


class NeedsApproval(catalog.Refused):
    """A name no launch has used, declared with no `--approved` under
    `declare.new_name = "approval"`."""

    code = "needs-approval"

    def __init__(self, name: str):
        self.name = name
        super().__init__("approved", f"{name} has never launched",
                         f"declare.new_name asks for --approved POINTER ({POINTER_SHAPE}) "
                         "naming where it was agreed")


class NoNamePattern(catalog.Refused):
    """A name that matches none of the patterns `declare.names` holds."""

    code = "no-name-pattern"

    def __init__(self, name: str, tried: Sequence[str]):
        self.name, self.tried = name, tuple(tried)
        super().__init__("name", f"{name} matches none of the names declare.names "
                                 f"admits: {', '.join(self.tried)}",
                         "declare a name one of those patterns admits")


class NewLane(catalog.Refused):
    """A name a lane-opening pattern admits only with a lane no seat has, declared with
    no `--approved`."""

    code = "new-lane"

    def __init__(self, name: str, pattern: str, lane: str):
        self.name, self.pattern, self.lane = name, pattern, lane
        super().__init__("approved", f"{name} opens the lane {lane} ({pattern}), and no "
                                     f"seat in {presets.FILE} has that lane yet",
                         f"a new lane needs --approved POINTER ({POINTER_SHAPE}) naming "
                         "where it was agreed")


class UnknownOwner(catalog.Refused):
    """The owner given is no live comms name, seat or launched name, and not `none`."""

    code = "unknown-owner"

    def __init__(self, owner: str):
        self.owner = owner
        super().__init__("owner", f"owner {owner} is no live comms name, seat or name a "
                                  "launch has used",
                         "give the agent that owns the work (moxi launcher presets list "
                         "shows the seats), or --owner none when no one does")


class Undeclared(catalog.Refused):
    """An agent's `run`, or `queue add` of an agent job, with no `--declaration` while
    the setting `declare_guard.enabled` is on (`declare_guard.refuse_undeclared`)."""

    code = "no-declaration"

    def __init__(self):
        from . import declare_guard

        super().__init__("declaration", declare_guard.REFUSAL,
                         "moxi launcher declare --help says what each answer is")


@dataclass(frozen=True)
class Declared:
    """What one declaration recorded and what the step prints: the stored row, whether
    the owner is running now, the rule lines it printed, whether it printed the
    new-name note, the `declare.names` pattern that admitted the name (None when the
    setting is empty), and the lane the name opens when it is a new one."""

    row: store.Declaration
    owner_running: bool
    rules: tuple[str, ...]
    has_note: bool = False
    pattern: str | None = None
    new_lane: str | None = None
    held: Any = None

    @property
    def exit_code(self) -> int:
        return exits.OK

    @property
    def lines(self) -> list[str]:
        row = self.row
        out = [f"declare {row.name}", "  " + "; ".join(facts(row))]
        if self.has_note:
            out.append(f"  note: {note(row.name)}")
        if self.pattern is not None:
            out.append(f"  pattern: {pattern_line(self.pattern, self.new_lane)}")
        out.append(f"  owner: {owner_line(row, running=self.owner_running)}")
        out.append(f"  kind: {row.kind}")
        if self.rules:
            out.append("rules:")
            out += [f"  {line}" for line in self.rules]
        if self.held is not None:
            out.append(self.held.held_line())
            if self.held.ring:
                out.append(f"  {self.held.ring}")
        out.append(f"--declaration {row.declaration_id}")
        return out

    @property
    def data(self) -> dict[str, Any]:
        row = self.row
        return {"outcome": "declared", "declaration": row.declaration_id,
                "name": row.name, "comms": row.comms or ABSENT, "seat": row.seat,
                "new": row.new, "owner": row.owner, "owner_running": self.owner_running,
                "kind": row.kind, "approved": row.approved,
                "note": note(row.name) if self.has_note else None,
                "rules": list(self.rules), "pattern": self.pattern,
                "new_lane": self.new_lane,
                **({"allow": row.allow} if row.allow is not None else {}),
                **({"held": self.held.data()} if self.held is not None else {})}


def facts(row: store.Declaration) -> list[str]:
    """The name's three facts, one phrase each."""
    used = "new (no launch has used it)" if row.new else "a launch has used it"
    seat = (f"seat {row.name} is in {presets.FILE}" if row.seat
            else f"no seat {row.name} in {presets.FILE}")
    return [f"name: {used}", seat, f"comms: {row.comms or ABSENT}"]


def note(name: str) -> str:
    """The note a new name gets under `declare.new_name = "note"`."""
    return f"{name} has never launched; test it against the rules below"


def pattern_line(pattern: str, new_lane: str | None) -> str:
    """The pattern that admitted the name, as the step prints it."""
    if new_lane is None:
        return pattern
    return f"{pattern}, opening the new lane {new_lane}"


def owner_line(row: store.Declaration, *, running: bool) -> str:
    """The owner as the step prints it, with the hand-over line when it runs and is not
    the name."""
    if running and row.owner != row.name:
        return (f"{row.owner} is running; hand the work to it instead, unless {row.name} "
                "is a second agent under it")
    return row.owner


def split(name: str) -> tuple[str, str | None]:
    """`name@scope` as the name and scope a launch's identity check asks comms about, as
    comms splits a tag: at the first `@`. A name with no `@` has no scope."""
    bare, sep, scope = name.partition("@")
    return (bare, scope) if sep else (name, None)


def declare(name: str, *, owner: str, kind: str, approved: str | None = None,
            env: Mapping[str, str] | None = None, comms: Any = None,
            rules: Sequence[str] | None = None, new_name: str | None = None,
            names: Sequence[str] | None = None,
            seats: Callable[[], Mapping[str, Any]] | None = None) -> Declared:
    """Test `name`, check `owner` and `kind`, record the declaration and return it. Raises
    a `catalog.Refused` with nothing recorded (see the module's text). `comms` is comms'
    API (read here when None; pass `False` for none), `rules` the rule lines
    (`declare.rules` when None), `new_name` what a new name meets (`declare.new_name`
    when None), `names` the name patterns (`declare.names` when None), and `seats`
    gives the presets file's seats (read here when None).
    `approved` is kept on the record as given."""
    if kind not in store.DECLARE_KINDS:
        raise BadKind(kind)
    if approved is not None and not POINTER.fullmatch(approved):
        raise BadPointer(approved)
    caller = os.environ if env is None else env
    if rules is None or new_name is None or names is None:
        from . import settings

        current = settings.current()
        if names is None:
            settings.names_problem(current)
        rules = current["declare.rules"] if rules is None else rules
        new_name = current["declare.new_name"] if new_name is None else new_name
        names = current["declare.names"] if names is None else names
    seat_names = (seats() if seats is not None else presets.read(env=env).seats)
    pattern, new_lane = _pattern(name, names, seat_names, approved)
    api = presets.comms_api() if comms is None else (comms or None)
    asked = identity.asks(api)
    state = _name_state(name, api) if asked else None
    conn = store.connect(env=env)
    try:
        new = not store.launched(conn, name)
        if new and new_name == APPROVAL and approved is None:
            raise NeedsApproval(name)
        running = False
        if owner != NO_OWNER:
            owner_state = _owner_state(owner, api) if asked else None
            running = owner_state == "held"
            if (owner_state not in OWNER_STATES and owner not in seat_names
                    and not store.launched(conn, owner)):
                raise UnknownOwner(owner)
        listing = allow.state_at_declare(name)
        row = store.add_declaration(
            conn, name=name, by=first.actor(caller), owner=owner, kind=kind,
            seat=name in seat_names, new=new, comms=state,
            actor_request_id=caller.get(REQUEST_ENV) or None, approved=approved,
            allow={"allow": listing} if listing is not None else None)
    finally:
        conn.close()
    held = None
    if listing == allow.ASKED:
        held = allow.ask(row, found=allow.current())
        row = held.row
    return Declared(row, running, tuple(str(line) for line in rules),
                    has_note=new and new_name == NOTE, pattern=pattern, new_lane=new_lane,
                    held=held)


def _pattern(name: str, names: Sequence[str], seat_names: Collection[str],
             approved: str | None) -> tuple[str | None, str | None]:
    """The pattern that admits `name` and the new lane it opens (None when it opens
    none), or (None, None) with no patterns; raises the refusal a name the patterns
    don't admit meets."""
    patterns = [str(p) for p in names]
    if not patterns:
        return None, None
    problem = name_patterns.first_problem(patterns)
    if problem is not None:
        raise ConfigError(None, "declare.names", problem,
                          "write each pattern as a name with <lane>, <lane:new> or <n> "
                          "where a part varies")
    found = name_patterns.match(name, patterns, seat_names)
    if found.admitted:
        return found.pattern, None
    if found.new_lane is None:
        raise NoNamePattern(name, found.tried)
    pattern, lane = found.new_lane
    if approved is None:
        raise NewLane(name, pattern, lane)
    return pattern, lane


def declare_queued(name: str, *, owner: str, by: str,
                   env: Mapping[str, str] | None = None,
                   seats: Callable[[], Mapping[str, Any]] | None = None
                   ) -> store.Declaration:
    """Record the unused one-off declaration for a queued run taking ``name``.

    The queue already chose the lane and therefore the name. This reads only the two
    stored facts a declaration keeps: whether the name is a seat and whether a launch
    has used it. It does not ask comms, apply the interactive declaration policy or
    refuse the name.
    """
    seat_names = seats() if seats is not None else presets.read(env=env).seats
    conn = store.connect(env=env)
    try:
        return store.add_declaration(
            conn, name=name, by=by, owner=owner, kind="one-off",
            seat=name in seat_names, new=not store.launched(conn, name))
    finally:
        conn.close()


def _name_state(name: str, api: Any) -> str:
    """comms' state of the name, or the refusal a launch claiming it would meet."""
    bare, scope = split(name)
    try:
        state = identity.ask(bare, scope, api)
    except ValueError as exc:
        raise identity.IdentityRefused(name, str(exc)) from exc
    except identity.daemon_errors(api) as exc:
        raise identity.CommsUnanswered(name, str(exc)) from exc
    refused = identity.judged(name, state)
    if refused is not None:
        raise refused
    return str(state.state)


def _owner_state(owner: str, api: Any) -> str | None:
    """comms' state of the owner's name, or None when it is not a name comms reads.
    Offline is a try-again, as for the name."""
    bare, scope = split(owner)
    try:
        state = identity.ask(bare, scope, api)
    except (ValueError, *identity.daemon_errors(api)):
        return None
    if state.state == "offline":
        raise identity.CommsOffline(owner, getattr(state, "reason", None))
    return str(state.state)


__all__ = ["ABSENT", "APPROVAL", "NOTE", "NO_OWNER", "OWNER_STATES", "POINTER",
           "POINTER_SHAPE", "BadKind", "BadPointer", "Declared", "NeedsApproval", "NewLane",
           "NoNamePattern", "Undeclared", "UnknownOwner", "declare", "declare_queued", "facts",
           "note", "owner_line", "pattern_line", "split"]
