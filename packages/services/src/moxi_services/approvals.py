"""Approvals: what lets a run that isn't the operator's turn a timer or a daemon on.

The rule, which `acts` and the CLI follow:

- Who is the person is one test, `moxi.terminal.person()` (`is_person`): terminals on
  standard input and output, no agent harness above the run, and a process walk that
  finds nothing of Moxi's above it and nothing it can't place. Every other run is not the
  person, and so is a test that raises.
- A turn-on (`enable`, `add --enable`) by the person acts at once and records an approval
  of the row as it then stands. A turn-on by anyone else needs a standing approval whose
  digest equals the row's digest now; without one it records a request (one per row, with
  a two-word code) and is refused with exit 3 and the block. A row the operator declined,
  unchanged, is refused with the decline's words.
- An approval is given at the operator's own terminal (`moxi services approve`), on the
  services page opened from there (its press carries the person mark; way `page`), by a
  message read through comms (`--approved comms:<id>`, `message_refusal`), or by a prompt
  typed to the asking agent's Claude session, which the prompt-approval guard records
  (`moxi_services.prompt_approval`, way `prompt`). Where the launcher is installed, an
  agent's refused turn-on also asks through it, and its yes is one more way (`asking`,
  way `launcher`). A yes by any way counts for a row behind a settings switch only while
  the core's settings history shows no change of the switch since the request
  (`switched_since`).
- An off ends an approval in use: the operator's off, the page's with the mark, and any
  off made
  outside `moxi services` (`ended_by_read`). Only another run's own `moxi services
  disable` of a row that is on, the page's without the mark among them, is a pause, and a paused approval turns the unchanged row
  on again. An approval is in use, and a pause of it over, from when its row is on,
  whoever turned it on: a turn-on outside `moxi services` ends nothing, and the next off
  outside does. No write may turn an off that `ended_by_read` would end into a standing
  approval: an approval of a row that is on is recorded as used (the person's turn-on
  once it succeeded, an approval of a row that already reads on), and an off by another
  run records what a read works out (`settle`), under the core
  lock and before they switch, so a pause is written only over an approval that still
  stands. The alert pass records it too, for a row that moved with no act (`moved`).
- An on and an off both made outside `moxi services` during a pause go unseen, and leave
  the approval standing, when no `enable`, `disable` or alert pass of services came while
  the row was on: services reads no supervisor's log for a turn-on that was undone, and
  `list`, `show`, the page and the doctor write nothing of what they saw. The exception is a row
  behind a settings switch (a module row, an adopted Linux timer): the core's settings
  history names who changed the switch last, so the off is seen there afterwards.

The digest (`read_digest`) covers what a row runs and when: a written row's kind, argv,
directory, schedule and `launches_session`; an adopted row's unit definition as the
supervisor holds it (`moxi.units.definition`) and `launches_session`; a module row's
declarations of every unit its switch turns on here. The block (`Digest.block`) is
rendered from the same, with each value on one printed line (`escape`).

A module's timer that declares no switch has no on and off, so no turn-on (`applies`).
What an approval covers there is the write of its unit (`writes`): the core writes such a
timer at `moxi install MODULE --units-only` only for the person at the keyboard, and
`enable` of the row is the same write for a run that isn't theirs. It takes the rule
above: the person's own run writes at once, any other needs a standing approval of the
row's digest now (`_write_digest`: that one timer's declaration), given by any of the
ways above but the launcher's, and without one records a request and is refused. The
approval is used once: the write ends it (`ENDED_WRITTEN`), so a later write of the same
timer asks again. It covers that row alone, and turns no switch.

What can't be read is a no: a digest that can't be made, a ledger or a message that can't
be read never turns anything on.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import re
import secrets
import shlex
import sys
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from types import SimpleNamespace

import moxi.config
import moxi.modules
from moxi import units

from . import rows, state, store
from .errors import Busy, Refused
from .rows import MODULE, ModuleRow, UserRow

#: The comms interface whose API has `attributed`, `caller_identity` and `chat_link`.
#: `attributed` at 8 passes the daemon's fields through, so a newer daemon's `person`
#: reads here as well; an older one gives none, which is no mark.
COMMS_INTERFACE = 8
#: The comms interface that says whether the daemon keeps the person mark.
MARK_INTERFACE = 11
#: Seconds a read of comms (who asks, whether a chat is linked) gets.
COMMS_SECONDS = 3.0
#: Who an approval given at the operator's own terminal is recorded as given by.
BY_PERSON = "the operator at their terminal"
#: Who an approval given on the services page, by a press with the person mark, is
#: recorded as given by.
BY_PAGE_PERSON = "the operator on the services page"
#: Who the settings history names for a switch `moxi services` changed: the acts, and the
#: services page.
BY_ACTS, BY_PAGE = "moxi services", "services page"
#: Who an approval's use is recorded by when the row was found on.
BY_OUTSIDE = "a turn-on outside moxi services"
#: Who asks when no comms name and no harness names the run.
NO_SESSION = "no session"
#: The words of a code. Two of them, drawn from a request's id and the row's digest,
#: make a request's code. Each is a plain word, distinct from the others by ear, and none
#: is a word the approval phrase reads.
WORDS: tuple[str, ...] = tuple("""
acorn album alpaca amber anchor apple apron arrow aspen atlas autumn avocado bacon
badge bagel bamboo banjo barley basket beacon beetle biscuit bison blanket blossom
bobcat bottle bramble breeze brick bridge bronze bubble bucket buffalo butter
cabbage cabin cactus camel camera candle canoe canyon caramel carpet cashew castle
celery cello cherry chestnut chimney cinder circle clover cobalt cocoa comet compass
cookie copper coral cotton cougar cradle crane crayon cricket crystal cumin cupcake
curtain daisy delta desert dolphin donkey dragon drum dune eagle easel ember emerald
engine falcon feather fennel ferry fiddle fig finch flame flamingo flint forest
fossil fox frost galaxy garden garlic gazelle gecko ginger glacier goblet goose
gopher gorilla granite grape gravel guitar hammer hamster harbor harvest hazel hedge
helmet heron hickory hippo honey hornet hyena igloo indigo iris island ivory jacket
jaguar jasmine jelly jigsaw juniper kayak kettle kitten kiwi koala ladder lagoon
lantern lemon lentil lettuce lily lion lizard llama lobster lotus magnet mammoth
mango maple marble marmot meadow melon mint mirror monkey mosaic moss muffin mustard
nectar needle nickel noodle nutmeg oasis oatmeal ocean octopus olive onion orange
orbit orchid owl oyster paddle pancake panda panther paper parrot parsley pasta
peach peanut pebble pelican pencil penguin pepper piano pickle pigeon pilot pine
pixel planet plum pony poppy potato pretzel pumpkin puzzle quartz quilt rabbit
radish raisin raven rhino ribbon river robin rocket rooster saddle saffron salmon
sandal sapphire satin scarf scooter shadow shell sherbet silver sketch skillet sled
slipper sloth snail sparrow spider spinach sprout spruce squirrel star stone summit
sunset swan tablet tadpole tango teapot thistle thunder tiger timber toffee tomato
topaz torch toucan tractor trout trumpet tuba tulip tundra turnip turtle tuxedo
valley vanilla velvet violet violin volcano waffle wagon walnut walrus weasel willow
window winter wizard wolf wombat yak yarrow yogurt zebra zephyr zinc zipper
""".split())
#: The words that make a message approve nothing, after case is folded and an
#: apostrophe dropped.
NEGATIONS = frozenset({"decline", "deny", "disapprove", "dont", "never", "no", "not"})
#: The word the approval phrase starts with.
APPROVE = "approve"

#: The states an approval reads as.
NONE, WAITING, DECLINED, APPROVED = "none", "waiting", "declined", "approved"
UNAPPROVED = "running without approval"
CHANGED = "changed since approved"
ENDED = "ended"
#: A module daemon's approval stands, but its files couldn't be read, so whether it is
#: still the approved version is not known.
NOT_KNOWN = "not known"
#: The reason a `NOT_KNOWN` row reads so.
UNREAD = "its files couldn't be read"

#: The reasons an approval ends with.
ENDED_CHANGED = "the row changed since it was approved"
ENDED_OFF_OUTSIDE = "the row was turned off outside moxi services"
ENDED_OFF_PERSON = "the operator turned the row off"
ENDED_OFF_PAGE = "the row was turned off from the services page"
ENDED_REVOKED = "revoked"
ENDED_DECLINED = "declined"
ENDED_APPROVED = "approved"
ENDED_REMOVED = "the row was removed"
ENDED_SWITCHED = "the row's switch was changed outside moxi services since the request"
ENDED_WRITTEN = "its unit was written"


# --- who asks -----------------------------------------------------------------------------

PERSON_KIND, OTHER_KIND = "person", "other"
#: The ways an approval is recorded by (the store's `approvals.way`).
WAY_TERMINAL, WAY_PAGE = "terminal", "page"


@dataclass(frozen=True)
class Caller:
    """Who an act is for. `kind` is `person` (the operator at their own terminal, as
    `is_person` answered, or a press on the services page that carries ui's person mark)
    or `other` (any other run: its turn-on needs an approval). `name` is who asks, shown
    and never judged (None: worked out when a request is recorded). `message` is the comms
    message id `--approved comms:<id>` names."""

    kind: str = OTHER_KIND
    name: str | None = None
    message: str | None = None
    #: What `name` is, for the request: `comms`, `harness` or `none` (`asker`); None
    #: when not known.
    asker: str | None = None
    #: The launcher's request `--request RID` names (`asking`).
    request: str | None = None
    #: The way the person's approval is recorded by: `terminal`, or `page` for a press
    #: on the services page.
    way: str = WAY_TERMINAL


#: The operator at their own terminal.
PERSON = Caller(PERSON_KIND, BY_PERSON)
#: A press on the services page that carries the person mark.
PAGE_PERSON = Caller(PERSON_KIND, BY_PAGE_PERSON, way=WAY_PAGE)


def other(name: str | None = None, message: str | None = None,
          asker: str | None = None, request: str | None = None) -> Caller:
    """A caller that isn't the person: its turn-on needs an approval."""
    return Caller(OTHER_KIND, name, message, asker, request)


def is_person() -> bool:
    """`moxi.terminal.person()`: True only when it answers True. A test that raises is
    a no."""
    import moxi.terminal

    try:
        return moxi.terminal.person() is True
    except Exception:  # noqa: BLE001 - a test that fails says no
        return False


def asker_name() -> str:
    """Who asks, for the request (`asker`'s name). Shown, never judged."""
    return asker()[0]


def asker() -> tuple[str, str]:
    """Who asks, for the request, and what that name is: the comms name the run's own
    session holds (`caller_identity`, kind `comms`), else the harness
    `moxi.terminal.agent()` names (`harness`), else `no session` (`none`)."""
    api = comms_api()
    if api is not None and callable(getattr(api, "caller_identity", None)):
        name = _bounded(api.caller_identity)
        if isinstance(name, str) and name:
            return name, store.ASKER_COMMS
    import moxi.terminal

    try:
        harness = moxi.terminal.agent()
    except Exception:  # noqa: BLE001 - an agent test that fails names no one
        harness = None
    if isinstance(harness, str) and harness:
        return harness, store.ASKER_HARNESS
    return NO_SESSION, store.ASKER_NONE


def _bounded(fn: Callable[[], object]):
    """`fn()`, or None when it raised or did not return in `COMMS_SECONDS`."""
    from .verdict import within

    try:
        done, value = within(fn, COMMS_SECONDS)
    except Exception:  # noqa: BLE001 - a read that fails counts as no answer
        return None
    return value if done else None


def comms_api(interface: int = COMMS_INTERFACE):
    """comms' API at `interface` (8 by default), or None without comms or without that
    interface."""
    from moxi import modules

    try:
        found = modules.load("comms", interface=interface)
    except Exception:  # noqa: BLE001 - a comms that won't load is no comms
        return None
    return found.api if found.ok else None


# --- which rows ---------------------------------------------------------------------------

def applies(row) -> bool:
    """Whether a row has an on and off an approval covers: a user timer or daemon, and a
    module row with a switch. A triggered row and a module row with no switch have none."""
    if isinstance(row, ModuleRow):
        return row.switch is not None and row.kind in ("daemon", "timer")
    return isinstance(row, UserRow) and row.kind in ("daemon", "timer")


def writes(row) -> bool:
    """Whether what an approval of `row` covers is the write of its unit (module doc): a
    module's timer that declares no switch. services' own module rows are never such a
    row: services writes its own units."""
    return (isinstance(row, ModuleRow) and row.kind == "timer" and row.switch is None
            and row.module != MODULE)


def covered(row) -> list[str]:
    """The row ids an approval of `row` stands for: a module row's every row behind the
    same switch, which one turn-on turns on together; else the row alone."""
    if isinstance(row, ModuleRow) and row.switch is not None:
        found, _ = rows.module_rows([row.module])
        same = sorted(r.id for r in found if r.switch == row.switch)
        return same if row.id in same else sorted([row.id, *same])
    return [row.id]


def arg(row) -> str:
    """How the CLI names a row: a user row's bare name, a module row's id."""
    return row.name if isinstance(row, UserRow) else row.id


# --- printing a value on one line ---------------------------------------------------------

_NAMED = {"\n": "\\n", "\r": "\\r", "\t": "\\t"}


def escape(text: object) -> str:
    """`text` on one printed line: line breaks, other control characters, format
    characters (the marks that change text direction among them), line and paragraph
    separators and unassigned code points are written as escapes."""
    out = []
    for ch in str(text):
        if ch in _NAMED:
            out.append(_NAMED[ch])
        elif unicodedata.category(ch) in ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"):
            point = ord(ch)
            out.append(f"\\x{point:02x}" if point < 0x100 else
                       f"\\u{point:04x}" if point < 0x10000 else f"\\U{point:08x}")
        else:
            out.append(ch)
    return "".join(out)


def _join(argv: Sequence[str]) -> str:
    return shlex.join([str(a) for a in argv])


# --- the digest and the block ------------------------------------------------------------

@dataclass(frozen=True)
class Digest:
    """A row's digest and its block. `value` is None when it can't be made, and
    `problem` then says why."""

    value: str | None
    block: tuple[str, ...] = ()
    problem: str | None = None
    #: The module daemons of the row whose files couldn't be read: what differs there
    #: is not known.
    unread: tuple[str, ...] = ()


def _sha(body: object) -> str:
    text = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _kind_word(kind: str) -> str:
    return "a timer" if kind == "timer" else "a program that stays on"


#: What a daemon's `when:` says.
DAEMON_WHEN = "at login, and kept running"


def _line(label: str, value: object) -> str:
    return f"  {label + ':':<6} {escape(value)}"


def _tail(decline: store.Decline | None, *, launches_session: bool) -> list[str]:
    from moxi import times

    out = []
    if launches_session:
        out.append("  starts an agent session")
    if decline is not None:
        out.append(f"  you declined this on {escape(times.moment(decline.declined))}")
    return out


def read_digest(row, *, decline: store.Decline | None = None) -> Digest:
    """Row `row`'s digest and block as the row stands now. `decline`, the decline on
    record for the row's id, adds its line to the block. A digest that can't be made
    (an adopted unit the supervisor can't give, a module whose declarations fail) is
    `Digest(None, problem=...)`."""
    try:
        if writes(row):
            return _write_digest(row, decline)
        if isinstance(row, ModuleRow):
            return _module_digest(row, decline)
        if row.form == "adopted":
            return _adopted_digest(row, decline)
        return _written_digest(row, decline)
    except Exception as exc:  # noqa: BLE001 - a digest that can't be made is a no
        return Digest(None, problem=f"{row.id}: what it runs can't be read ({exc})")


def _written_digest(row: UserRow, decline) -> Digest:
    body = {"form": "written", "kind": row.kind, "argv": list(row.argv or ()),
            "cwd": row.cwd, "every": row.every, "at": list(row.at) if row.at else None,
            "days": list(row.days) if row.days else None,
            "launches_session": bool(row.launches_session)}
    lines = [f"{escape(row.id)}, {_kind_word(row.kind)}",
             _line("runs", _join(row.argv or ()))]
    if row.cwd:
        lines.append(_line("in", row.cwd))
    lines.append(_line("when", rows.schedule_text(row) if row.kind == "timer"
                       else DAEMON_WHEN))
    lines += _tail(decline, launches_session=row.launches_session)
    return Digest(_sha(body), tuple(lines))


def _adopted_digest(row: UserRow, decline) -> Digest:
    found = units.definition(row.unit)
    if found.digest is None:
        why = found.problem or "the supervisor gave no definition"
        return Digest(None, problem=f"{row.id}: its unit {row.unit} can't be read: {why}")
    body = {"form": "adopted", "kind": row.kind, "unit": found.digest,
            "launches_session": bool(row.launches_session)}
    parts = _parts(found)
    lines = [f"{escape(row.id)}, {_kind_word(row.kind)}", _line("unit", row.unit)]
    lines += [_line("runs", value) for value in parts.runs] or [_line("runs", "?")]
    lines += [_line("in", value) for value in parts.dirs]
    if row.kind == "timer":
        lines += [_line("when", value) for value in parts.when] or [
            _line("when", "no schedule the supervisor holds")]
    else:
        lines.append(_line("when", DAEMON_WHEN))
    lines += _short_lines("also", parts.other)
    if parts.env:
        lines += _short_lines("env", sorted(set(parts.env)))
    lines += _tail(decline, launches_session=row.launches_session)
    return Digest(_sha(body), tuple(lines))


def _short_lines(label: str, items: Sequence[str], width: int = 72) -> list[str]:
    """`items` joined with commas, in lines of about `width` characters, the first one
    labelled."""
    out: list[str] = []
    current = ""
    for item in (escape(i) for i in items):
        if current and len(current) + 2 + len(item) > width:
            out.append(current)
            current = item
        else:
            current = f"{current}, {item}" if current else item
    if current:
        out.append(current)
    pad = " " * (len(label) + 3)
    return [f"  {label + ':':<6} {line}" if n == 0 else f"  {pad:<6} {line}"
            for n, line in enumerate(out)]


@dataclass
class _Parts:
    runs: list[str] = field(default_factory=list)
    dirs: list[str] = field(default_factory=list)
    when: list[str] = field(default_factory=list)
    env: list[str] = field(default_factory=list)
    other: list[str] = field(default_factory=list)
    #: A Task Scheduler task's folder for each of its actions, in `runs`' order, None
    #: for one that names none; empty for the other backends, whose one folder is
    #: every command's.
    action_dirs: list[str | None] = field(default_factory=list)


#: systemd properties, by where the block puts them.
_SYSTEMD_RUNS = ("ExecStart",)
_SYSTEMD_DIRS = ("WorkingDirectory",)
_SYSTEMD_WHEN = ("TimersCalendar", "TimersMonotonic")
_SYSTEMD_ENV = ("Environment",)
#: launchd keys, by where the block puts them.
_LAUNCHD_WHEN = ("StartCalendarInterval", "StartInterval")
_ENV_NAME = re.compile(r"(?:^|\s)\"?([A-Za-z_][A-Za-z0-9_]*)=")


def _parts(found) -> _Parts:
    """A unit definition's fields, sorted into what runs, where, when, the names of its
    environment variables (never their values) and the rest."""
    parts = _Parts()
    if found.backend == "launchd":
        for _source, name, value in found.fields:
            try:
                decoded = json.loads(value)
            except ValueError:
                decoded = value
            if name == "Label":
                continue
            if name == "ProgramArguments" and isinstance(decoded, list):
                parts.runs.append(_join(decoded))
            elif name == "Program":
                parts.runs.append(str(decoded))
            elif name == "WorkingDirectory":
                parts.dirs.append(str(decoded))
            elif name in _LAUNCHD_WHEN:
                parts.when.append(f"{name} {value}")
            elif name == "EnvironmentVariables" and isinstance(decoded, dict):
                parts.env += [str(k) for k in decoded]
            else:
                parts.other.append(f"{name}={value}")
        return parts
    if found.backend == "schtasks":
        for _source, _name, value in found.fields:
            _task_parts(value, parts)
        return parts
    for _source, name, value in found.fields:
        if name in _SYSTEMD_RUNS:
            parts.runs.append(value)
        elif name in _SYSTEMD_DIRS:
            parts.dirs.append(value)
        elif name in _SYSTEMD_WHEN:
            parts.when.append(value)
        elif name in _SYSTEMD_ENV:
            parts.env += _ENV_NAME.findall(value)
        else:
            parts.other.append(f"{name}={value}")
    return parts


def _task_parts(xml: str, parts: _Parts) -> None:
    """A Task Scheduler task's XML: each action's command and arguments, its directory,
    and each trigger with its settings."""
    import xml.etree.ElementTree as ET

    def local(tag: str) -> str:
        return tag.rsplit("}", 1)[-1]

    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        parts.other.append(f"xml={xml}")
        return
    for node in root.iter():
        tag = local(node.tag)
        if tag == "Exec":
            fields = {local(child.tag): (child.text or "").strip() for child in node}
            parts.runs.append(" ".join(v for v in (fields.get("Command"),
                                                   fields.get("Arguments")) if v))
            parts.action_dirs.append(fields.get("WorkingDirectory") or None)
            if fields.get("WorkingDirectory"):
                parts.dirs.append(fields["WorkingDirectory"])
        elif tag.endswith("Trigger") and tag != "Triggers":
            leaves = [f"{local(n.tag)}={(n.text or '').strip()}" for n in node.iter()
                      if n is not node and len(n) == 0 and (n.text or "").strip()]
            parts.when.append(" ".join([tag, *leaves]))


def _module_units(row: ModuleRow) -> list[tuple[str, str, Mapping]]:
    """Every unit row `row`'s switch turns on here, as `(id, kind, declaration)`, sorted
    by id."""
    declared = units.declarations(row.module)
    out = []
    for kind, table in (("daemon", declared.daemons), ("timer", declared.timers)):
        for name, entry in table.items():
            if entry.get("switch") != row.switch:
                continue
            platforms = entry.get("platforms")
            if platforms and sys.platform not in platforms:
                continue
            out.append((rows.row_id(row.module, name), kind, entry))
    return sorted(out, key=lambda unit: unit[0])


def _units_body(switch: str | None, found: Sequence[tuple[str, str, str]]) -> dict:
    """What a module row's digest holds of the units its switch turns on, `(id, kind,
    declaration digest)` each, sorted by id."""
    return {"form": "module", "switch": switch,
            "units": [[ident, kind, digest] for ident, kind, digest in sorted(found)]}


#: The most units an approval names that its module no longer declares here for which
#: `held_own` tries each kind.
_KINDS_TRIED = 4


def held_own(row: ModuleRow, approval: store.Approval) -> bool:
    """Whether `approval` of module row `row` held a change of the operator's own: its
    digest is not that of the units it covered alone, as the core wrote them. An approval
    that names no units, or more units the module no longer declares than `_KINDS_TRIED`,
    counts as one that did."""
    held = approval.unit_digests()
    if not held:
        return True
    try:
        kinds = {ident: kind for ident, kind, _entry in _module_units(row)}
    except Exception:  # noqa: BLE001 - declarations that can't be read can't tell
        return True
    unknown = sorted(ident for ident in held if ident not in kinds)
    if len(unknown) > _KINDS_TRIED:
        return True
    for choice in itertools.product(("daemon", "timer"), repeat=len(unknown)):
        kind_of = {**kinds, **dict(zip(unknown, choice, strict=True))}
        body = _units_body(row.switch, [(ident, kind_of[ident], digest)
                                        for ident, digest in held.items()])
        if _sha(body) == approval.digest:
            return False
    return True


def _module_digest(row: ModuleRow, decline) -> Digest:
    found = _module_units(row)
    if not any(ident == row.id for ident, _kind, _entry in found):
        return Digest(None, problem=f"{row.id}: its module no longer declares it here")
    body = _units_body(row.switch, [(ident, kind, units.digest(entry))
                                    for ident, kind, entry in found])
    from .daemons import readings

    # A daemon whose unit differs from what Moxi wrote: what it starts now is part of
    # what is approved, and shown.
    found_drifts, unread = readings(row)
    drifted = {d.ident: d for d in found_drifts}
    if drifted:
        body["drift"] = {ident: d.body() for ident, d in sorted(drifted.items())}
    first = [u for u in found if u[0] == row.id]
    rest = [u for u in found if u[0] != row.id]
    lines: list[str] = []
    for n, (ident, kind, entry) in enumerate(first + rest):
        if n == 1:
            lines.append(f"  its switch {escape(row.switch)} also turns on:")
        lines += _unit_lines(ident, kind, entry)
        if ident in drifted:
            lines += drifted[ident].lines()
    lines += _tail(decline, launches_session=False)
    return Digest(_sha(body), tuple(lines), unread=tuple(unread))


def _unit_lines(ident: str, kind: str, entry: Mapping) -> list[str]:
    """A module unit's lines of a block: what it is, what it runs, where and when."""
    lines = [f"{escape(ident)}, {_kind_word(kind)}"]
    argv = entry.get("argv") or [entry.get("command", "?"), *(entry.get("args") or ())]
    lines.append(_line("runs", _join(argv)))
    if entry.get("cwd"):
        lines.append(_line("in", entry["cwd"]))
    if kind == "timer":
        at, days = entry.get("at"), entry.get("days")
        text = rows.schedule_text(SimpleNamespace(
            every=entry.get("every"), at=tuple(at) if at else None,
            days=tuple(days) if days else None))
        lines.append(_line("when", text or "no schedule declared"))
    else:
        lines.append(_line("when", DAEMON_WHEN))
    return lines


#: The line of a block that says what is approved is a unit's write.
WRITE_LINE = "  it has no switch: once its unit is written, it runs as scheduled"


def _write_digest(row: ModuleRow, decline) -> Digest:
    """The digest and block of the write of a timer with no switch (`writes`): that one
    timer's declaration here, and nothing of any other unit or module."""
    entry = units.declarations(row.module).timers.get(row.name)
    platforms = None if entry is None else entry.get("platforms")
    if entry is None or (platforms and sys.platform not in platforms):
        return Digest(None, problem=f"{row.id}: its module no longer declares it here")
    body = {"form": "write", "unit": row.id, "kind": "timer", "digest": units.digest(entry)}
    lines = [*_unit_lines(row.id, "timer", entry), WRITE_LINE,
             *_tail(decline, launches_session=False)]
    return Digest(_sha(body), tuple(lines))


# --- the code and the phrase -------------------------------------------------------------

def code(request_id: str, digest: str) -> str:
    """The two words of a request's code, drawn from its id and the row's digest."""
    seed = hashlib.sha256(f"{request_id}:{digest}".encode()).digest()
    first = int.from_bytes(seed[:8], "big") % len(WORDS)
    second = int.from_bytes(seed[8:16], "big") % len(WORDS)
    if second == first:
        second = (second + 1) % len(WORDS)
    return f"{WORDS[first]} {WORDS[second]}"


def new_request_id() -> str:
    """A random request id."""
    return secrets.token_hex(8)


def words_of(text: str) -> list[str]:
    """`text`'s words for the phrase: case folded, an apostrophe of either shape dropped
    (it joins its word), any other punctuation parting words."""
    folded = str(text).casefold().replace("'", "").replace("\u2019", "")
    return re.findall(r"[^\W_]+", folded)


def phrase_approves(text: str, code_words: str) -> bool:
    """Whether `text` holds the approval phrase for `code_words`: `approve` followed
    directly by the two code words, each a whole word, and none of `NEGATIONS`."""
    found = words_of(text)
    if NEGATIONS & set(found):
        return False
    wanted = [APPROVE, *code_words.split()]
    span = len(wanted)
    return any(found[i:i + span] == wanted for i in range(len(found) - span + 1))


# --- the ways and the texts ---------------------------------------------------------------

def chat_link():
    """comms' `chat_link()` answer, or None when comms is absent, lacks interface 8, or
    the read fails or overruns."""
    api = comms_api()
    if api is None or not callable(getattr(api, "chat_link", None)):
        return None
    return _bounded(api.chat_link)


def person_mark() -> bool:
    """Whether the running comms daemon keeps the person mark, so a message of the
    operator's own can approve. No comms at interface 11, a read that fails or overruns,
    and an older daemon all say no."""
    api = comms_api(MARK_INTERFACE)
    if api is None or not callable(getattr(api, "keeps_person_mark", None)):
        return False
    return _bounded(api.keeps_person_mark) is True


def ways(row, code_words: str) -> list[str]:
    """One line for each way to approve that works here: the operator's own terminal,
    always; a message through the connector's chat only when comms reads the chat as
    linked; a comms message of the operator's own only when comms keeps the person
    mark; a prompt typed to this Claude session only when the prompt-approval guard runs
    in it (`prompt_approval.typed_yes_works`) and there is a code to say; the services
    page only when the shell installed here offers it (`page_offered`)."""
    name = arg(row)
    out = [f"at their own terminal: moxi services approve {name}"]
    if page_offered():
        out.append("on the services page")
    link = chat_link()
    identity = getattr(link, "identity", None)
    if link is not None and getattr(link, "linked", False) is True and identity:
        out.append(f"through {escape(identity)}: it sends you a message that says "
                   f'"approve {code_words}", and you run moxi services enable {name} '
                   "--approved comms:<id>")
    if person_mark():
        out.append(f'in a comms message of their own that says "approve {code_words}", '
                   f"and you run moxi services enable {name} --approved comms:<id>")
    if code_words:
        from . import prompt_approval

        if prompt_approval.typed_yes_works():
            out.append(f'by saying "approve {code_words}" to you in this session')
    return out


#: The ui interface whose shell keeps the person mark on a page's request.
UI_MARK_INTERFACE = 4


def page_offered() -> bool:
    """Whether the services page, where the operator approves with a press, is offered
    here: ui loads at the interface whose shell keeps the person mark, and gives that
    mark's read. A load that fails, an older ui, and any error say no."""
    try:
        found = moxi.modules.load("ui", interface=UI_MARK_INTERFACE)
        return bool(found.ok) and callable(getattr(found.api, "person", None))
    except Exception:  # noqa: BLE001 - a read that fails says no
        return False


def chat_linked() -> bool:
    """Whether comms reads the operator's chat as linked now (`chat_link`)."""
    link = chat_link()
    return (link is not None and getattr(link, "linked", False) is True
            and bool(getattr(link, "identity", None)))


def refusal(row, block: Sequence[str], how: Sequence[str], *,
            chat: bool | None = None) -> list[str]:
    """The refusal of a turn-on with no approval, line by line. `chat` says whether
    comms reads the operator's chat as linked (read now when None); when it isn't, the
    block says so (`told.NO_CHAT`)."""
    from . import told

    linked = chat_linked() if chat is None else chat
    act = "be written" if writes(row) else "turn on"
    return [f"{row.id} is not approved to {act} from here. The operator approves it once.",
            "Put this to them exactly as it stands, block and all:",
            "",
            *block,
            *([] if linked else [told.NO_CHAT]),
            "",
            "They can approve in any of these ways:",
            *how,
            "",
            "Then run this command again."]


def declined_text(row, decline: store.Decline) -> str:
    """The refusal of a turn-on the operator declined."""
    from moxi import times

    return (f"The operator declined {row.id} on {times.moment(decline.declined)}. "
            "Don't ask again unless they bring it up.")


# --- a message as the approval -----------------------------------------------------------

POINTER = re.compile(r"comms:([^\s]+)")


def message_id(pointer: str) -> str | None:
    """The message id in `comms:<id>`, or None for anything else."""
    found = POINTER.fullmatch(str(pointer))
    return found.group(1) if found else None


def read_message(ident: str) -> tuple[dict | None, str | None]:
    """Message `ident` as comms attributes it, and the connector's identity (None when
    it can't be read). Raises `Refused` without comms or its interface 8, and when comms
    refuses the read; `Busy` (exit 75) when comms' daemon is down or does not answer."""
    api = comms_api()
    if api is None or not callable(getattr(api, "attributed", None)):
        raise Refused(f"comms with interface {COMMS_INTERFACE} is not installed here, so "
                      f"no message can approve: comms:{ident}", None)
    try:
        message = api.attributed(ident)
    except Exception as exc:  # noqa: BLE001 - sorted by kind below
        names = {cls.__name__ for cls in type(exc).__mro__}
        if names & {"DaemonOffline", "DaemonTimeout", "TimeoutError"}:
            raise Busy(f"comms' daemon did not answer, so comms:{ident} was not read "
                       f"({exc}); try again") from None
        raise Refused(f"comms did not give comms:{ident}: {exc}", None) from None
    link = chat_link()
    identity = getattr(link, "identity", None)
    return message, identity if isinstance(identity, str) and identity else None


def instant(stamp: object) -> float | None:
    """A time as seconds since the epoch, whatever form it is written in (ISO 8601, with
    a zone or UTC, or a number); None when it isn't one."""
    if isinstance(stamp, bool):
        return None
    if isinstance(stamp, (int, float)):
        return float(stamp)
    if not isinstance(stamp, str) or not stamp.strip():
        return None
    try:
        parsed = datetime.fromisoformat(stamp.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.timestamp()


def message_refusal(message: dict | None, request: store.Request | None,
                    connector: str | None, ident: str) -> str | None:
    """Why message `ident` does not approve `request`, or None when it does. It counts
    only when comms attributes it `verified`; its author is the connector's identity
    `connector` (the whole qualified name) or one of tier `operator` whose message
    carries comms' person mark (`person` True); it was sent at or after the request; and
    its text holds the approval phrase with the request's code. The row's digest still
    being the request's is checked by the caller, under the core lock."""
    if message is None:
        return f"comms holds no message comms:{ident}"
    if request is None:
        return "there is no waiting request for it to approve"
    author = message.get("author") if isinstance(message.get("author"), dict) else {}
    if author.get("attribution") != "verified":
        return "comms does not attribute its author as verified"
    name, tier = author.get("name"), author.get("tier")
    from_connector = connector is not None and isinstance(name, str) and name == connector
    from_operator = tier == "operator" and message.get("person") is True
    if not (from_connector or from_operator):
        return ("its author is neither the connector's identity nor the operator with "
                "comms' person mark")
    sent, asked = instant(message.get("timestamp")), instant(request.asked)
    if sent is None or asked is None or sent < asked:
        return "it was not sent after the request"
    if not phrase_approves(str(message.get("text") or ""), request.code):
        return f'its text does not say "approve {request.code}"'
    return None


# --- what counts as changed --------------------------------------------------------------

def unit_digests(row) -> dict[str, str] | None:
    """A module row's digest of each unit its switch turns on here, by row id, for its
    approval's record; None for any other row, or when the declarations can't be read."""
    if not isinstance(row, ModuleRow) or writes(row):
        return None
    try:
        return {ident: units.digest(entry) for ident, _kind, entry in _module_units(row)}
    except Exception:  # noqa: BLE001 - declarations that can't be read record none
        return None


def _written(module: str, name: str):
    """The core's record of the last write of `module/name`, or None when there is none
    or it can't be read."""
    try:
        return units.written(module, name)
    except Exception:  # noqa: BLE001 - a record that can't be read is no record
        return None


def _program_changed(module: str, name: str, record) -> bool:
    """Whether the supervisor's unit of timer `module/name` would start a program other
    than the one its write record holds. A read that fails, and no record, is no change."""
    if record is None:
        return False
    try:
        refs = units.ids(module, name, "timer")
        if not refs:
            return False
        found = units.program(refs[0])
    except Exception:  # noqa: BLE001 - a read that fails is no change
        return False
    if not getattr(found, "ok", False):
        return False
    return tuple(found.argv) != tuple(record.program)


def changed_timers(row: ModuleRow, approval: store.Approval) -> list[str]:
    """The timers of a module row's switch that changed since `approval`, by row id:
    what the core last wrote differs from what was approved (a unit the install held back
    is not written, so it ends nothing), or the supervisor's unit starts another program
    than the one written. A module's daemons are never counted here: `daemons` puts a
    changed program back and tells of the rest."""
    recorded = approval.unit_digests()
    try:
        declared = {ident: (kind, entry) for ident, kind, entry in _module_units(row)}
    except Exception:  # noqa: BLE001 - declarations that can't be read show no change
        declared = {}
    idents = sorted(set(recorded or {}) | set(declared))
    out = []
    for ident in idents:
        kind, entry = declared.get(ident, ("timer", None))
        if kind != "timer":
            continue
        module, name = rows.parse_id(ident)
        record = _written(module, name)
        if record is None:
            continue
        if recorded is not None and ident in recorded:
            moved_on = record.digest != recorded[ident]
        else:
            # An approval recorded before each unit's digest was kept: a write made
            # after it, of a declaration the approval didn't cover, is a change.
            given, at = instant(approval.given), instant(record.at)
            moved_on = (entry is not None and record.digest == units.digest(entry)
                        and _module_digest_value(row) != approval.digest
                        and given is not None and at is not None and at > given)
        if moved_on or _program_changed(module, name, record):
            out.append(ident)
    return out


def _module_digest_value(row: ModuleRow) -> str | None:
    try:
        return _module_digest(row, None).value
    except Exception:  # noqa: BLE001 - a digest that can't be made is none
        return None


def acted_change(row, approval: store.Approval, digest: Digest) -> bool:
    """Whether row `row` changed since `approval` in a way services acts on: its digest
    differs (`read_digest`); for a written timer also when the supervisor's unit starts
    another program than the one written; for a module row, when one of its switch's
    timers changed (`changed_timers`). A module's own daemon keeps its approval here
    (`daemons`). A digest that can't be read is no change."""
    if isinstance(row, ModuleRow):
        return bool(changed_timers(row, approval))
    if digest.value is not None and digest.value != approval.digest:
        return True
    if row.form == "written" and row.kind == "timer":
        return _program_changed(MODULE, row.name, _written(MODULE, row.name))
    return False


# --- a yes typed at `moxi install` -------------------------------------------------------

#: Who gave an approval typed at `moxi install`.
BY_INSTALL = "the operator, at moxi install"


def install_yes(row, digest: Digest | None = None) -> bool:
    """Whether the core's write record holds the operator's yes at `moxi install`
    (`written(...).person`) for exactly what row `row` is now: a written row's unit, or
    every unit a module row's switch turns on. An adopted row, a record that can't be
    read and a digest that isn't the one written are no."""
    try:
        if isinstance(row, ModuleRow):
            if row.switch is None:
                return False
            found = _module_units(row)
            if not found:
                return False
            for ident, _kind, entry in found:
                module, name = rows.parse_id(ident)
                record = _written(module, name)
                if record is None or record.person is not True \
                        or record.digest != units.digest(entry):
                    return False
            return True
        if not isinstance(row, UserRow) or row.form != "written":
            return False
        from .units import entry as unit_entry

        record = _written(MODULE, row.name)
        return (record is not None and record.person is True
                and record.digest == units.digest(unit_entry(row)))
    except Exception:  # noqa: BLE001 - a read that fails is a no
        return False


def install_approval(row, digest: str) -> store.Approval:
    """The approval a yes at `moxi install` counts as, before it is recorded."""
    return store.Approval(0, row.id, digest, "install", None, store.now(), BY_INSTALL)


# --- the state ----------------------------------------------------------------------------

@dataclass(frozen=True)
class State:
    """A row's approval as the reads show it: `state` (`STATES`), its waiting request,
    standing approval and decline, and the reason for an end or a change."""

    state: str
    request: store.Request | None = None
    approval: store.Approval | None = None
    decline: store.Decline | None = None
    reason: str | None = None


STATES = (NONE, WAITING, DECLINED, APPROVED, UNAPPROVED, CHANGED, ENDED, NOT_KNOWN)


def _switch_of(row) -> tuple[str, str] | None:
    """The settings key, as `(module, key)`, that is the row's on and off: a module row's
    switch, an adopted Linux timer's key; None for a row the supervisor turns on and off."""
    if isinstance(row, ModuleRow):
        return None if row.switch is None else (row.module, row.switch)
    return (MODULE, state.key(row.name)) if state.is_wrapped(row) else None


def reads_on(row, st, *, flag: bool | None) -> bool:
    """Whether row `row` reads on. Behind a settings switch: the switch on, and the
    supervisor not reading the unit disabled. Any other row: the supervisor reading it
    enabled, whatever the store's flag says (a turn-on outside `moxi services` leaves the
    flag off), or the flag on where the supervisor can't say."""
    enabled = getattr(st, "enabled", None)
    if _switch_of(row) is None and enabled is True:
        return True
    return flag is True and enabled is not False


def reads_off(row, st, *, flag: bool | None) -> bool:
    """Whether row `row` reads off: the supervisor reading it disabled, or its settings
    switch off. A state that can't be read is not off."""
    return getattr(st, "enabled", None) is False or (
        flag is False and _switch_of(row) is not None)


def _switched_by_another(row) -> bool:
    """Whether the last change of the row's settings switch, as the core's settings
    history has it, was made by something other than `moxi services`. False for a row with
    no such switch, and where the history holds no change of it or can't be read."""
    switch = _switch_of(row)
    if switch is None:
        return False
    try:
        changes = moxi.config.history(*switch, tail=1)
    except (OSError, ValueError):
        return False
    return bool(changes) and changes[-1].get("by") not in (BY_ACTS, BY_PAGE)


def switched_since(row, since: str, *, unread: bool | None = True) -> bool | None:
    """Whether the row's settings switch was changed by something other than `moxi
    services` after `since` (a request's time), as the core's settings history has it.
    False for a row with no such switch; `unread` where the history can't be read."""
    switch = _switch_of(row)
    if switch is None:
        return False
    start = instant(since)
    try:
        changes = moxi.config.history(*switch, tail=None)
    except (OSError, ValueError):
        return unread
    for change in changes:
        if change.get("by") in (BY_ACTS, BY_PAGE):
            continue
        at = instant(change.get("at"))
        if at is None or start is None or at > start:
            return True
    return False


def _off_outside(row, approval: store.Approval, *, flag: bool | None, st) -> bool:
    """Whether the row was turned off outside `moxi services` while `approval` was in
    use. Under a pause the row is off already, so only what the pause didn't do counts: a
    settings switch that reads off and that another changed last, or a timer behind such
    a switch whose schedule, which the switch leaves armed, reads disabled."""
    if approval.used is None:
        return False
    if approval.paused is None:
        return reads_off(row, st, flag=flag)
    if flag is False and _switched_by_another(row):
        return True
    return (row.kind == "timer" and _switch_of(row) is not None
            and getattr(st, "enabled", None) is False)


def _taken_up(row, approval: store.Approval, *, flag: bool | None, st) -> bool:
    """Whether the row reads on while `approval` is on record as unused or paused."""
    return ((approval.used is None or approval.paused is not None)
            and reads_on(row, st, flag=flag))


def moved(row, ledger: store.Ledger, *, flag: bool | None, st) -> bool:
    """Whether the row was turned on or off since its standing approval's record was
    written, so that `settle` has something to record. False with no such approval."""
    standing = ledger.standing(row.id)
    return standing is not None and (_off_outside(row, standing, flag=flag, st=st)
                                     or _taken_up(row, standing, flag=flag, st=st))


def ended_by_read(row, approval: store.Approval, digest: Callable[[], Digest], *,
                  flag: bool | None, st) -> str | None:
    """Why row `row`'s standing approval no longer counts, as a read sees it, or None:
    the row was turned off outside `moxi services` while it was in use, or changed."""
    if _off_outside(row, approval, flag=flag, st=st):
        return ENDED_OFF_OUTSIDE
    value = digest().value
    if value is not None and value != approval.digest:
        return ENDED_CHANGED
    return None


def _once(digest: Callable[[], Digest]) -> Callable[[], Digest]:
    """`digest`, read at most once."""
    seen: list[Digest] = []

    def read() -> Digest:
        if not seen:
            seen.append(digest())
        return seen[0]
    return read


def state_of(row, ledger: store.Ledger, *, flag: bool | None, st,
             digest: Callable[[], Digest]) -> State | None:
    """Row `row`'s approval state, worked out and never written; None for a row with no
    on and off of its own. `digest` is called only when a standing approval or a decline
    needs it."""
    if not applies(row):
        return _write_state(row, ledger, digest) if writes(row) else None
    digest = _once(digest)
    standing = ledger.standing(row.id)
    waiting = ledger.waiting(row.id)
    decline = ledger.decline(row.id)
    if standing is not None:
        why = ended_by_read(row, standing, digest, flag=flag, st=st)
        if why == ENDED_CHANGED:
            return State(CHANGED, waiting, standing, decline, why)
        if why is not None:
            return State(ENDED, waiting, standing, decline, why)
        if standing.paused and _taken_up(row, standing, flag=flag, st=st):
            standing = replace(standing, paused=None, paused_by=None)
        if isinstance(row, ModuleRow) and digest().unread:
            return State(NOT_KNOWN, waiting, standing, decline, UNREAD)
        return State(APPROVED, waiting, standing, decline)
    if ledger.mark(row.id) is not None or ledger.hold(row.id) is not None:
        # A turn-off or hold still to finish, or a daemon's new version held back: never
        # one that was never approved.
        last = ledger.last_ended(row.id)
        return State(ENDED, waiting, last, decline,
                     last.end_reason if last is not None else ENDED_CHANGED)
    yes = _install_yes_state(row, ledger, digest, waiting, decline)
    if yes is not None:
        return yes
    if reads_on(row, st, flag=flag):
        return State(UNAPPROVED, waiting, None, decline)
    if waiting is not None:
        return State(WAITING, waiting, None, decline)
    if decline is not None:
        return State(DECLINED, None, None, decline)
    last = ledger.last_ended(row.id)
    if last is not None and last.end_reason != ENDED_REMOVED:
        return State(ENDED, None, last, None, last.end_reason)
    return State(NONE)


def _write_state(row, ledger: store.Ledger, digest: Callable[[], Digest]) -> State | None:
    """The state of a timer with no switch (`writes`): that of its unit's write, read
    from the ledger alone. None while nothing of it is on record, as for every row with
    no on and off of its own."""
    standing = ledger.standing(row.id)
    waiting = ledger.waiting(row.id)
    decline = ledger.decline(row.id)
    if standing is not None:
        value = digest().value
        if value is not None and value != standing.digest:
            return State(CHANGED, waiting, standing, decline, ENDED_CHANGED)
        return State(APPROVED, waiting, standing, decline)
    if waiting is not None:
        return State(WAITING, waiting, None, decline)
    if decline is not None:
        return State(DECLINED, None, None, decline)
    return None


def _install_yes_state(row, ledger: store.Ledger, digest: Callable[[], Digest], waiting,
                       decline) -> State | None:
    """APPROVED for a row whose yes at `moxi install` stands and isn't taken yet."""
    if not isinstance(row, ModuleRow) and getattr(row, "form", None) != "written":
        return None
    found = digest()
    if found.value is None or (row.id, found.value) in ledger.taken:
        return None
    if not install_yes(row, found):
        return None
    return State(APPROVED, waiting, install_approval(row, found.value), decline)


def state_json(found: State | None) -> dict | None:
    """A state for `--json`; None for a row with no on and off of its own."""
    if found is None:
        return None
    request = found.request
    approval = found.approval
    decline = found.decline
    return {
        "state": found.state,
        "reason": found.reason,
        "request": None if request is None else {
            "code": request.code, "asked_by": request.asked_by, "asked": request.asked,
            "block": request.block.split("\n"), "rid": request.rid},
        "approval": None if approval is None else {
            "way": approval.way, "pointer": approval.pointer, "approved": approval.given,
            "by": approval.given_by, "used": approval.used, "used_by": approval.used_by,
            "paused": approval.paused, "paused_by": approval.paused_by,
            "ended": approval.ended},
        "decline": None if decline is None else {
            "by": decline.declined_by, "declined": decline.declined,
            "holds": decline.live},
    }


def state_lines(found: State | None) -> list[str]:
    """A state for `show`, as lines without their label."""
    from moxi import times

    if found is None:
        return []
    head = found.state
    if found.state == WAITING and found.request is not None:
        request = found.request
        head = (f"waiting: asked by {escape(request.asked_by)} at "
                f"{times.moment(request.asked)}, code {request.code}")
        if request.rid:
            head += f", launcher request {request.rid}"
    elif found.state == DECLINED and found.decline is not None:
        head = (f"declined by {escape(found.decline.declined_by)} at "
                f"{times.moment(found.decline.declined)}")
    elif found.state in (APPROVED, NOT_KNOWN) and found.approval is not None:
        approval = found.approval
        how = ("on the services page" if approval.way == WAY_PAGE
               else "at the terminal" if not approval.pointer
               else f"by a prompt in session {escape(approval.pointer.rpartition('@')[0])}"
               if approval.way == "prompt" else f"through {approval.pointer}")
        head = f"approved {how} at {times.moment(approval.given)}"
        if approval.paused:
            head += f"; paused at {times.moment(approval.paused)}"
        if found.state == NOT_KNOWN:
            head += f"; whether it still is is {NOT_KNOWN}: {found.reason}"
    elif found.reason:
        head = f"{found.state}: {found.reason}"
    out = [head]
    if found.state != WAITING and found.request is not None:
        out.append(f"a request waits: asked by {escape(found.request.asked_by)}, code "
                   f"{found.request.code}"
                   + (f", launcher request {found.request.rid}" if found.request.rid
                      else ""))
    if found.request is not None:
        out += found.request.block.split("\n")
    return out


# --- the ledger's writes -----------------------------------------------------------------

#: Who asks for a changed row's new version, in the request services records with the
#: message.
BY_CHANGE = "moxi services, for the new version"


def settle(row, ledger: store.Ledger, digest: Digest, *, flag: bool | None, st,
           by: str = BY_OUTSIDE) -> store.Approval | None:
    """Record what a read works out for row `row`'s standing approval: its end (a change
    services acts on, `acted_change`, or an off made outside `moxi services`), or, where
    the row reads on, its use, by `by`, which ends a pause. Returns the approval that
    still stands, or None. The caller holds the core lock.

    An end is written in one transaction with the message the operator must hear and,
    for a change of a row that reads on, the mark of what is left to do (`to turn off`,
    or `to hold back` for an adopted daemon); a change also records a waiting request for
    the new version, whose code the message gives. The caller then finishes the mark."""
    standing = ledger.standing(row.id)
    if standing is None:
        return None
    if _off_outside(row, standing, flag=flag, st=st):
        why = ENDED_OFF_OUTSIDE
    elif acted_change(row, standing, digest):
        why = ENDED_CHANGED
    else:
        if _taken_up(row, standing, flag=flag, st=st):
            mark_used(row, by=by)
        return standing
    was_on = reads_on(row, st, flag=flag)
    store.write(lambda conn: _end_told(conn, row, why, digest, was_on=was_on))
    return None


def approved_lines(ledger: store.Ledger, approval: store.Approval) -> list[str]:
    """The block `approval` approved: as it recorded it, else the block of the request
    it answered; empty when neither is on record."""
    if approval.block:
        return approval.block.split("\n")
    for request in reversed(ledger.requests):
        if request.row == approval.row and request.digest == approval.digest:
            return request.block.split("\n")
    return []


def _end_told(conn, row, why: str, digest: Digest, *, was_on: bool) -> str | None:
    """In the caller's transaction: end row `row`'s approval (each row its switch covers)
    for `why`, record the message, a request for a changed row's new version, and the
    mark of what is left to do. Returns the message's id; None (and only the end) for a
    store before version 6."""
    from . import told

    ledger = store.ledger_of(conn)
    standing = ledger.standing(row.id)
    idents = covered(row)
    for ident in idents:
        store.end_approval(conn, ident, why)
    if standing is None or not store.is_told_store(conn):
        return None
    name = arg(row)
    agent = told.agent_of(conn, row.id)
    mark = asked = None
    if why == ENDED_OFF_OUTSIDE:
        subject, text = told.off_outside(row.id, name, row.kind, given=standing.given)
    else:
        request = (_ask(conn, row, digest, asked_by=BY_CHANGE, asker=store.ASKER_SERVICES)
                   if digest.value is not None else None)
        kind = "timer" if isinstance(row, ModuleRow) else row.kind
        kept = None
        if kind == "daemon":
            holds = row.form == "adopted"
            kept = told.daemon_kept(units.backend(), held=holds)
            mark = "to hold back" if holds else None
        elif was_on:
            mark = "to turn off"
        texts = dict(given=standing.given, before=approved_lines(ledger, standing),
                     after=list(digest.block), was_on=was_on, daemon_kept=kept)
        subject, text = told.changed(row.id, name, kind,
                                     code=None if request is None else request.code,
                                     **texts)
        asks = told.asks_of(kind, was_on=was_on, held=mark == "to hold back")
        if asks is not None and request is not None:
            _, words = told.changed(row.id, name, kind, code=None, asks=asks, **texts)
            asked = (asks, request.id, words)
    message = told.owe(conn, subject, text, idents, agent=agent, asks=asked)
    if mark is not None:
        store.set_mark(conn, row.id, mark, message)
    return message


def forget(conn, row, *, caller: Caller | None) -> None:
    """In the caller's transaction: forget a removed row's approvals; a row approved and
    removed by a run that isn't the person's (the page's without the mark among them)
    also records the message."""
    from . import told

    ledger = store.ledger_of(conn)
    standing = ledger.standing(row.id)
    if (standing is not None and caller is not None and caller.kind == OTHER_KIND
            and store.is_told_store(conn)):
        subject, text = told.removed(row.id, row.kind, given=standing.given,
                                     block=approved_lines(ledger, standing),
                                     by=caller.name or NO_SESSION)
        told.owe(conn, subject, text, [row.id])
    store.forget_approvals(conn, row.id)


def ask(row, digest: Digest, *, asked_by: str, asker: str | None = None) -> store.Request:
    """Row `row`'s waiting request for `digest`: the one there, when its digest is the
    same, else a new one with a code no other waiting request has, the old one ended.
    `asker` is what `asked_by` is (`store.ASKER_*`). The caller holds the core lock."""
    return store.write(lambda conn: _ask(conn, row, digest, asked_by=asked_by, asker=asker))


def _ask(conn, row, digest: Digest, *, asked_by: str, asker: str | None) -> store.Request:
    led = store.ledger_of(conn)
    waiting = led.waiting(row.id)
    if waiting is not None and waiting.digest == digest.value:
        if waiting.asker == store.ASKER_SERVICES and asker not in (None, store.ASKER_SERVICES):
            # services' own request for a changed row's new version: the caller that asks
            # for it now is who asked.
            conn.execute("UPDATE requests SET asked_by = ?, asker = ? WHERE id = ?",
                         (asked_by, asker, waiting.id))
            return replace(waiting, asked_by=asked_by, asker=asker)
        return waiting
    if waiting is not None:
        store.end_request(conn, row.id, ENDED_CHANGED)
    taken = store.waiting_codes(conn)
    while True:
        request_id = new_request_id()
        words = code(request_id, digest.value)
        if words not in taken:
            break
    request = store.Request(request_id, row.id, digest.value, words,
                            "\n".join(digest.block), asked_by, store.now(), asker=asker)
    store.insert_request(conn, request)
    return request


def record(row, digest: str, *, way: str, pointer: str | None, by: str,
           used_by: str | None = None, block: Sequence[str] | None = None) -> None:
    """Record an approval of row `row` (and every row its switch covers) at `digest`,
    end its waiting request as approved, and take its decline off the record. With
    `used_by`, the approval is recorded as in use by them from now: the row is on (the
    module doc's rule), so an off made outside `moxi services` ends it. `block` is what
    was approved; a module row's approval also keeps the digest of each unit its switch
    covers (`unit_digests`). A yes at `moxi install` (way `install`) is recorded as taken
    for each row it covers, so it is never counted again."""
    held = unit_digests(row)
    text = None if block is None else "\n".join(block)

    def change(conn):
        for ident in covered(row):
            store.insert_approval(conn, row=ident, digest=digest, way=way,
                                  pointer=pointer, by=by, block=text, units=held)
            if used_by is not None:
                store.mark_used(conn, ident, by=used_by)
            if way == "install" and store.is_told_store(conn):
                store.set_taken(conn, ident, digest)
        store.end_request(conn, row.id, ENDED_APPROVED)
        store.clear_decline(conn, row.id)
    store.write(change)


def mark_used(row, *, by: str) -> None:
    """Record the use of row `row`'s approval now (each row its switch covers), clearing
    any pause."""
    store.write(lambda c: [store.mark_used(c, ident, by=by) for ident in covered(row)])


def turned_off(row, caller: Caller) -> None:
    """After `disable`: an approval of the row ends when the person turned it off, at
    their terminal or on the page with the mark, and is paused when any other run did.
    For another run the caller has already settled, before the switch and under the
    same core lock, the end a read works out (`settle`), so only an approval that still
    stands is paused (the module doc's rule). The person's off also ends the row's open
    request, approval or none: a yes given before it counts for nothing.
    """
    by = caller.name or (BY_PERSON if caller.kind == PERSON_KIND else NO_SESSION)
    reason = ENDED_OFF_PAGE if caller.way == WAY_PAGE else ENDED_OFF_PERSON

    idents = covered(row)
    ledger = store.read_ledger()
    standing = any(ledger.standing(ident) is not None for ident in idents)
    if caller.kind == OTHER_KIND and not standing:
        return
    if caller.kind != OTHER_KIND and not standing and ledger.waiting(row.id) is None:
        return

    def change(conn):
        for ident in idents:
            if caller.kind == OTHER_KIND:
                store.mark_paused(conn, ident, by=by)
            else:
                store.end_approval(conn, ident, reason)
        if caller.kind != OTHER_KIND:
            store.end_request(conn, row.id, reason)
    store.write(change)


def revoke(row) -> tuple[bool, bool]:
    """End row `row`'s approval (each row its switch covers) and its waiting request:
    whether there was an approval, and whether there was a request."""
    def change(conn):
        approved = any([store.end_approval(conn, ident, ENDED_REVOKED)
                        for ident in covered(row)])
        return approved, store.end_request(conn, row.id, ENDED_REVOKED)
    return store.write(change)


def decline(row, digest: str, *, by: str) -> None:
    """The operator's decline of row `row` at `digest`: its waiting request and approval
    end, and the decline is kept by the row's id."""
    def change(conn):
        for ident in covered(row):
            store.end_approval(conn, ident, ENDED_DECLINED)
        store.end_request(conn, row.id, ENDED_DECLINED)
        store.set_decline(conn, row.id, digest, by=by)
    store.write(change)


__all__ = [
    # keep-sorted start
    "APPROVE",
    "APPROVED",
    "BY_ACTS",
    "BY_CHANGE",
    "BY_INSTALL",
    "BY_OUTSIDE",
    "BY_PAGE",
    "BY_PAGE_PERSON",
    "BY_PERSON",
    "CHANGED",
    "COMMS_INTERFACE",
    "COMMS_SECONDS",
    "Caller",
    "DAEMON_WHEN",
    "DECLINED",
    "Digest",
    "ENDED",
    "MARK_INTERFACE",
    "NEGATIONS",
    "NONE",
    "NOT_KNOWN",
    "NO_SESSION",
    "PAGE_PERSON",
    "PERSON",
    "STATES",
    "State",
    "UI_MARK_INTERFACE",
    "UNAPPROVED",
    "UNREAD",
    "WAITING",
    "WAY_PAGE",
    "WAY_TERMINAL",
    "WORDS",
    "WRITE_LINE",
    "acted_change",
    "applies",
    "approved_lines",
    "arg",
    "ask",
    "asker",
    "asker_name",
    "changed_timers",
    "chat_link",
    "chat_linked",
    "code",
    "comms_api",
    "covered",
    "decline",
    "declined_text",
    "escape",
    "forget",
    "held_own",
    "install_approval",
    "install_yes",
    "instant",
    "is_person",
    "mark_used",
    "message_id",
    "message_refusal",
    "moved",
    "other",
    "page_offered",
    "person_mark",
    "phrase_approves",
    "read_digest",
    "read_message",
    "record",
    "refusal",
    "revoke",
    "settle",
    "state_json",
    "state_lines",
    "state_of",
    "switched_since",
    "turned_off",
    "unit_digests",
    "ways",
    "words_of",
    "writes",
    # keep-sorted end
]
