"""Child presets: saved setups for a session another session launches, and which of them a
launch turns on.

A child preset is a third preset kind beside the seat and the project preset, a
`[child.NAME]` table in the user's `presets.toml`:

    [child.reviewer]
    start = "fork"
    trigger = "prompt-submit"
    brief = "Read the agent's last answer and list any claim it did not check."

    [seat.planner.child.reviewer]   # the nested settings: on for this seat
    hold = "until-report"

**Where one comes from.** A name resolves, first match wins: the user's `[child.NAME]`;
then a child preset a module ships, read from the entry point group `GROUP`
(`moxi.launcher.presets`), each entry naming a TOML file in its package that holds
`[child.NAME]` tables. A name two modules ship is refused for both (`child-conflict`). A
user's table of a shipped name replaces the shipped one whole. A child preset may start
from another with `from = "NAME"`, one level deep: its own keys win key by key, its
`report` table's included.

A shipped `[child.NAME]` table holding only `retired = "TEXT"` is a retired marker,
not a preset. It is left out of the catalogue. Turning it on is refused
`retired-child` with the shipping module's text; using it as `from` adds the copy fix.
A user's table of the same name replaces the marker as it replaces a shipped preset.

**Turning one on.** A child is on for a launch when its name appears in the launch's
nested settings: `[defaults.child.NAME]` (every launch), the named preset's
`child.NAME` (`[seat.S.child.NAME]`, `[project.P.child.NAME]`), or `--child NAME`; and
`--leave-out child.NAME` takes one out. Layers resolve as rows do, each later one
winning key by key: the saved child preset, `[defaults.child.NAME]`, the preset's
`child.NAME`. The command line turns a child on by name only. Moxi ships no child turned
on. A child that reports to its caller runs only through `launch_child`, so
`[defaults.child.NAME]` turns it on for no launch: it is the layer `launch_child` reads
over the saved preset. Named in a preset's nested table or with `--child`, it is refused
(`child-no-caller`).

**The keys** are `KEYS` and the `report` table's `REPORT_KEYS`, each general, each a
`KeySpec` that the check, the page's form and the catalog's text all read; the tables a
child holds are `TABLES` and the rows it takes in a form of its own (`slot` as a list)
`ROW_FORMS`. A child preset may also set catalog rows. A fork takes only rows whose `fork` class is `own`, or
the tool-limit rows (`FORK_ROWS`); a fork setting a copied row is refused
(`child-fork-row`). A fresh child takes any row. A fork leaves the context keys
(`FORK_UNUSED`) unused: setting one on a fork is refused (`child-key`).

**Refusals**, each a `ChildRefused` with its code: `unknown-child`, `child-conflict`,
`child-key` (a key no child takes, a key of the wrong type or out of range, a `from`
chain deeper than one, a brief set two ways, a `brief_add` with no brief),
`child-fork-row`, `child-needs` (an unmet need: a module or a condition, from the
child's keys or its `requires`), `child-no-parent`, `child-no-caller`, and `not-yet` (a
value this launcher can't run yet).

**Where a session child runs** is the first of its `target` list that can run here
(`target_here`): `slot` where slots run, `headless` everywhere, so `["slot",
"headless"]` falls back to headless where slots don't run. A list none of whose places
can run here is refused `child-needs`. A key this launcher does not know is refused like any other: the child never runs
with a key left out. `slot` may be a list of slot numbers (`slot = [18, 19]`): the child
runs in the first of them that is free when it fires (`firing.free_slot`).

**A status line** (`status = "parent-tools"`): while the child's invocation is open, each
of its parent's tool results carries one line for it and one for each of its own children
fired since (`listen_status`). `status_label` names a child on the line (its name when
unset) and `status_tags` lists the words of its fire text's head the line may show.

**A child's own children.** A child preset may turn on children for its own launch, as a
seat preset does: `[child.A.child.B]` turns B on for each launch of A, B's saved preset
under the nested table's keys. They are resolved and checked with the launch that turns
A on (`resolve_on`), recorded under A's `children`, and so on A's own launch row, where
`moxi launcher child B` inside A finds them. Two levels at most: a child of a child that
names children of its own is refused (`child-key`).

**Every fired child's first turn holds its fire text** (`build_brief`): the text goes
below the brief under `FIRE_HEADING`, unless it is empty or the first turn already holds
it: a fresh child whose context copies it, or a builder's brief that quotes it word for
word on lines of its own (`quotes_fire_text`). A `brief` or `brief_file` brief always
gets it. A child's `brief_add` goes between the brief and the fire text, after a blank
line: text a preset adds to the brief its one brief way gives, a module builder's
included. It is not a brief way of its own: set with none of the three, it is refused
(`child-key`).

**A brief in two parts.** A firing that can steer a later part into its child sets
`BriefFacts.later_ok`; a `brief_from` builder called with it may return a pair, the
brief's first text and a function of no arguments that builds the rest (`Brief.later`).
The `brief_add` and the fire text go with the first text, and the firing runs the rest
after the launch (`later_text`). A pair given to a firing without `later_ok` fails its
launch.

`resolve_on` is what a launch calls: the children on, each `Child` with its settings
resolved and checked. The launch row records them under `children`.
"""

from __future__ import annotations

import importlib
import re
import tomllib
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType

from moxi import modules

# keep-sorted start
from . import parent_refuse
from .catalog import Refused
# keep-sorted end

#: The entry point group a module ships its child presets in.
GROUP = "moxi.launcher.presets"
#: The entry point group a module registers its brief builders in.
BRIEFS_GROUP = "moxi.launcher.briefs"
#: The entry point group a module registers report reference kinds in.
REFERENCE_KINDS_GROUP = "moxi.turns.reference_kinds"
#: The table every child lives under, in a presets file and nested in a preset.
TABLE = "child"
#: Where a child preset came from when the user saved it.
USER = "user"
#: The catalog row a child may set to a list of slot numbers, the first free one taken.
SLOT = "slot"
#: The key that puts a status line for the child on its parent's tool results
#: (`listen_status`), and the one value it takes.
STATUS = "status"
STATUS_PARENT_TOOLS = "parent-tools"
#: The status line's label for the child (its name when unset) and the words its fire
#: text's head may hold that the line shows.
STATUS_LABEL = "status_label"
STATUS_TAGS = "status_tags"
#: A status label: words of letters, digits, `-` and `_`, one space between them.
_STATUS_LABEL = re.compile(r"[A-Za-z0-9_-]+(?: [A-Za-z0-9_-]+){0,5}")
#: A status tag: one word of letters, digits, `-` and `_`.
_STATUS_TAG = re.compile(r"[A-Za-z0-9_-]{1,40}")
#: The heading line the fire text goes under, below a brief that does not hold it.
FIRE_HEADING = "The text that fired you:"
#: The heading for the fire text of a child started by its parent's by-name ask.
ASK_HEADING = "The main agent asks:"
#: The contexts that put the fire text in a fresh child's first turn ahead of its brief.
_CONTEXT_HOLDS_TEXT = frozenset({"prompt", "recent-turns"})
#: The prefix `--leave-out` takes a child out by.
LEAVE_OUT_PREFIX = "child."
#: The value types a key spec names.
_ENUM, _INT, _STR, _LIST, _BOOL, _TABLE = "enum", "int", "string", "list", "bool", "table"


@dataclass(frozen=True)
class KeySpec:
    """One key a preset takes: its type, default, the values an enum takes or a list's
    items may be, an int's bounds, the form text that presents it, and `check`, the
    function that says why a value is refused (None when it is taken) where the type,
    the values and the bounds don't say it all. A table's `keys` are the keys it holds,
    when it holds keys of its own. `examples` are values given only as suggestions, where
    the check takes others too, and `look_up` the command that lists the values this
    computer has."""

    kind: str
    default: object
    values: tuple[str, ...] = ()
    low: int | None = None
    high: int | None = None
    doc: str = ""
    label: str | None = None
    group: str | None = None
    items: str | None = None
    check: Callable[[object], str | None] | None = None
    keys: Mapping[str, KeySpec] | None = None
    examples: tuple[str, ...] = ()
    look_up: str | None = None


def _status_problem(value: object) -> str | None:
    """Why a `status` value is refused, or None: it takes `parent-tools`."""
    return None if value == STATUS_PARENT_TOOLS else f"must be {STATUS_PARENT_TOOLS!r}"


def _status_label_problem(value: object) -> str | None:
    """Why a `status_label` value is refused, or None: it takes a few plain words."""
    return None if isinstance(value, str) and _STATUS_LABEL.fullmatch(value) else \
        "must be at most six words of letters, digits, - and _"


def _status_tags_problem(value: object) -> str | None:
    """Why a `status_tags` value is refused, or None: it takes a list of plain words."""
    if isinstance(value, list) and all(isinstance(v, str) and _STATUS_TAG.fullmatch(v)
                                       for v in value):
        return None
    return "must be a list of single words of letters, digits, - and _"


def _slot_list_problem(value: object) -> str | None:
    """Why a `slot` list is refused, or None: it holds slot numbers (1-999)."""
    if isinstance(value, list) and _slot_list(value) is not None:
        return None
    return "as a list must hold slot numbers (1-999)"


KEYS: Mapping[str, KeySpec] = MappingProxyType({
    "from": KeySpec(_STR, "", doc="Start with another child preset's saved values.",
                    label="Start from"),
    "start": KeySpec(_ENUM, "fork", ("fork", "fresh"),
                     doc="Start by forking the parent session, or as a fresh session."),
    "context": KeySpec(_ENUM, "none", ("none", "prompt", "recent-turns"),
                       doc="Context copied into a fresh child."),
    "context_turns": KeySpec(_INT, 3, low=1, high=20,
                             doc="Recent turns copied when context uses recent turns."),
    "route": KeySpec(_ENUM, "session", ("session", "subagent"),
                     doc="How the child is started."),
    "target": KeySpec(_LIST, ["headless"], ("slot", "headless"),
                      doc="Places tried for the child, in order.", items="target"),
    "brief": KeySpec(_STR, "", doc="The child's inline first turn."),
    "brief_file": KeySpec(_STR, "", doc="A file holding the child's first turn.",
                          label="Brief file"),
    "brief_from": KeySpec(_STR, "", doc="A module brief builder, as module.name.",
                          label="Brief builder"),
    "brief_add": KeySpec(_STR, "", doc="Text added below the brief, ahead of the text "
                         "that fired the child.", label="Added to the brief"),
    "trigger": KeySpec(_ENUM, "none", ("prompt-submit", "none"),
                       doc="The parent event that starts this child."),
    "trigger_prompts": KeySpec(_ENUM, "own", ("own", "own-and-deliveries"),
                               doc="Which submitted prompts trigger the child."),
    "refire": KeySpec(_ENUM, "replace", ("replace", "feed"),
                      doc="Replace an earlier firing, or feed work into its running turn."),
    "parent_replies": KeySpec(_ENUM, "none", ("none", "feed", "feed-and-wait"),
                              doc="Whether the parent's own-turn replies feed the child.",
                              label="Parent replies"),
    "parent_instructions": KeySpec(_STR, "", doc="Start context given to the parent while "
                                                   "this child is on.",
                                  label="Parent instructions"),
    "parent_reminder": KeySpec(_STR, "", doc="Text added to each of the parent's own "
                               "prompts while this child is on, and to its tool calls as "
                               "parent_reminder_calls says.",
                               label="Parent reminder"),
    "parent_reminder_calls": KeySpec(_INT, 0, low=0,
                                     doc="Main-loop tool calls in a turn between parent "
                                     "reminders on tool calls; 0 adds none there.",
                                     label="Parent reminder calls"),
    "fork_notice": KeySpec(_STR, "", doc="The line a fork's first turn ends with; empty "
                           "gives the general line naming the child.",
                           label="Fork notice"),
    "hold": KeySpec(_ENUM, "none", ("none", "timed", "until-report"),
                    doc="How long the parent waits after starting the child."),
    "hold_s": KeySpec(_INT, 10, low=1, high=600,
                      doc="Seconds the parent waits for a timed hold."),
    "hold_cap_s": KeySpec(_INT, 120, low=1, high=3600,
                          doc="Most seconds the parent waits for a report."),
    "report_grace_s": KeySpec(_INT, 60, low=0, high=3600,
                              doc="Seconds a reporting child gets after its run limit.",
                              label="Report grace"),
    "delivery": KeySpec(_ENUM, "while-running", ("with-prompt", "while-running"),
                        doc="When the child receives its work."),
    "late_report": KeySpec(_ENUM, "at-once", ("at-once", "next-prompt", "log", "wake"),
                           doc="What happens when a report arrives after the hold."),
    "lost_notice": KeySpec(_STR, "", doc="The line the parent is told when this child's "
                           "report does not arrive; empty gives turns' neutral line.",
                           label="Lost notice"),
    "name": KeySpec(_STR, "", doc="The name used for the child session."),
    "lifetime": KeySpec(_ENUM, "with-parent", ("until-report", "with-parent"),
                        doc="How long the child session may live."),
    parent_refuse.KEY: KeySpec(_LIST, [], doc="Calls refused in the parent session while "
                               "this child is on, each command:<words> or tool:<name>.",
                               label="Parent refusals"),
    "requires": KeySpec(_LIST, [], doc="Modules this child needs.", items="module"),
    STATUS: KeySpec(_STR, "", doc="Show the child on a line after each of its parent's "
                    "tool results while it runs; unset shows none.", label="Status line",
                    values=(STATUS_PARENT_TOOLS,), check=_status_problem),
    STATUS_LABEL: KeySpec(_STR, "", doc="The child's name on the status line, at most six "
                          "words of letters, digits, - and _; the child's name when "
                          "unset.", label="Status label", check=_status_label_problem),
    STATUS_TAGS: KeySpec(_LIST, [], doc="The words of the fire text's head the status "
                         "line may show, each a single word of letters, digits, - and _.",
                         label="Status tags", items="word", check=_status_tags_problem),
})
REPORT_KEYS: Mapping[str, KeySpec] = MappingProxyType({
    "to": KeySpec(_ENUM, "none", ("parent", "caller", "none"),
                  doc="Where the child sends its report.", group="Report"),
    "fields": KeySpec(_LIST, [], doc="Fields included in the report.", group="Report",
                      items="field"),
    "references": KeySpec(_LIST, [], doc="Reference kinds included in the report.",
                          group="Report", items="reference"),
    "checklist": KeySpec(_LIST, [], doc="Checklist items the report must mark. When "
                         "this is not set, a child whose parent replies are fed checks "
                         "assumptions and claims; an empty list turns the check off.",
                         group="Report", items="checklist item"),
    "tries": KeySpec(_INT, 3, low=1, high=10,
                     doc="Attempts made to deliver the report.", group="Report"),
    "nothing_found": KeySpec(_STR, "", doc="Report text when the child finds nothing.",
                             group="Report"),
    "deliver_nothing_found": KeySpec(_BOOL, default=False,
                                     doc="Deliver a report when nothing is found.",
                                     group="Report"),
    "stream_findings": KeySpec(_BOOL, default=False,
                               doc="Send unchecked findings before the final report.",
                               group="Report"),
    "group_by_topic": KeySpec(_BOOL, default=False,
                              doc="With stream_findings, the child names two or three "
                              "topics first, tags each finding with one and sends one "
                              "done line per finished topic.",
                              group="Report"),
    "at_limit": KeySpec(_ENUM, "checked", ("checked", "as-is"),
                        doc="How the final report is accepted at the run limit.",
                        group="Report", label="At run limit"),
})
#: The tables a child preset holds beside its keys: its report, whose keys are
#: `REPORT_KEYS`, and its own children, each a child preset of `KEYS`.
TABLES: Mapping[str, KeySpec] = MappingProxyType({
    "report": KeySpec(_TABLE, None, doc="Where and how the child reports.",
                      group="Report", keys=REPORT_KEYS),
    TABLE: KeySpec(_TABLE, None, doc="Children turned on for each launch of this child, "
                   "one table each; their own children are refused.",
                   label="Its own children", items="child preset", keys=KEYS),
})
#: The catalog rows a child takes in a form a launch doesn't: `slot` as a list of slot
#: numbers, the first free one of which the child runs in.
ROW_FORMS: Mapping[str, KeySpec] = MappingProxyType({
    SLOT: KeySpec(_LIST, [], doc="Slot numbers tried in order; the child runs in the "
                  "first of them that is free when it fires.", label="Slots",
                  items="slot number", check=_slot_list_problem),
})
#: The catalog rows a fork takes though their `fork` class is not `own`: the tool and
#: run limits, which the child may make narrower than the copied parent rows.
FORK_ROWS = frozenset({"tool_limit", "tool_limit_list", "run_limit_s",
                       "run_limit_calls"})
#: The child keys a fork leaves unused: it carries the session's own conversation, so
#: the context a fresh child copies means nothing to it. A fork setting one is refused
#: (`child-key`); `show` and the page mark them unused for a fork.
FORK_UNUSED = frozenset({"context", "context_turns"})
#: The Pi request APIs whose forks were measured to read their parent's prompt cache.
FORK_CACHE_MEASURED = frozenset({"anthropic-messages"})
#: The Pi request APIs whose forks are known or likely to miss their parent's prompt
#: cache, so a child fork is refused there.
FORK_REFUSED_APIS = frozenset({"openai-codex-responses", "openai-responses"})
#: The catalog rows a subagent route can enforce on its fork request.
_SUBAGENT_ROWS = frozenset({"tool_limit", "tool_limit_list"})
#: The harnesses a launch runs no children on: a child there is refused `child-needs`, and
#: the page server's catalog sends such a harness no child form.
NO_CHILDREN = frozenset({"codex"})
#: The turns interface that exposes adapter capabilities.
_TURNS_INTERFACE = 6
#: The values this launcher can't run yet, by key: a child naming one is refused
#: `not-yet`, naming the value. Every value of every key runs now, so it is empty.
NOT_YET: Mapping[str, frozenset] = MappingProxyType({})
#: A child's name, as comms' sender form takes a word: lower-case letters and digits,
#: starting with a letter.
NAME_FORM = re.compile(r"[a-z][a-z0-9]*")
_PRESET_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_BRIEF_FROM = re.compile(r"([a-z][a-z0-9]*)\.([A-Za-z_][A-Za-z0-9_]*)")


# -- refusals ----------------------------------------------------------------------------

class ChildRefused(Refused):
    """A child preset a launch can't take, with the code that says why."""

    def __init__(self, code: str, child: str, problem: str, hint: str):
        self.code = code
        self.child = child
        super().__init__(f"child.{child}", problem, hint)


def _hint_leave_out(name: str) -> str:
    return f"or leave the child out with --leave-out {LEAVE_OUT_PREFIX}{name}"


def _adapter_capabilities(harness: str) -> frozenset[str]:
    """Capabilities turns' adapter for ``harness`` declares, or none without that API."""
    found = modules.load("turns", interface=_TURNS_INTERFACE)
    if not found.ok or found.api is None:
        return frozenset()
    return frozenset(found.api.adapter_capabilities(harness))


def can_steer(harness: str) -> bool:
    """Whether turns can steer a running turn of `harness`."""
    return "steer" in _adapter_capabilities(harness)


def _checklist_problems(name: str, entries: Sequence[str]) -> list[ChildRefused]:
    """Refusals for a report `checklist`, checked with turns' own `checklist_item`:
    a `child-needs` naming turns when turns cannot be loaded, and a `child-key` for
    each entry turns' rule refuses, naming the entry and the accepted forms."""
    found = modules.load("turns", interface=_TURNS_INTERFACE)
    api = found.api if found.ok and found.api is not None else None
    check = getattr(api, "checklist_item", None) if api is not None else None
    if not callable(check) and isinstance(getattr(api, "__name__", None), str):
        try:
            check = getattr(importlib.import_module(f"{api.__name__}.report"),
                            "checklist_item", None)
        except Exception:  # noqa: BLE001 -- an unreadable turns leaves the need below
            check = None
    if not callable(check):
        return [ChildRefused(
            "child-needs", name, f"child.{name} needs turns: turns checks its "
            "report checklist", "install or upgrade moxi-turns, or remove "
            f"report.checklist from child.{name}")]
    problems: list[ChildRefused] = []
    for entry in entries:
        try:
            check(entry)
        except Exception as exc:  # noqa: BLE001 -- turns names the accepted forms
            problems.append(ChildRefused(
                "child-key", name, f"report.checklist: {exc}",
                "use a built-in item (assumptions, claims) or "
                "'Heading: what to check' in report.checklist"))
    return problems


# -- the presets -------------------------------------------------------------------------

@dataclass(frozen=True)
class Saved:
    """A child preset as saved: its name, its own keys, and where it came from (`user`,
    or the shipping module's name)."""

    name: str
    values: Mapping[str, object]
    origin: str


@dataclass(frozen=True)
class Retired:
    """A child preset name a module retired: its name, migration text and module."""

    name: str
    text: str
    origin: str


@dataclass(frozen=True)
class Child:
    """A child turned on for a launch: its preset's name, its settings resolved (every key
    of `KEYS` at its value, `report` a table of every `REPORT_KEYS` key, and each catalog
    row the layers set under `rows`), where its preset came from, and the `name` it runs
    under."""

    preset: str
    settings: Mapping[str, object]
    origin: str

    @property
    def name(self) -> str:
        return str(self.settings.get("name") or self.preset)

    def as_json(self) -> dict:
        """The child as the launch row records it under `children`."""
        return {"preset": self.preset, "origin": self.origin, **_plain(self.settings)}


def _plain(value):
    if isinstance(value, Mapping):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def _module_entries(entries: Iterable | None) -> list:
    if entries is not None:
        return list(entries)
    from moxi import modules

    return list(modules.extensions(GROUP))


def _read_shipped(entries: Iterable | None = None
                  ) -> tuple[dict[str, Saved], dict[str, Retired], dict[str, list[str]]]:
    """The child presets installed modules ship: `(active, retired, conflicts)`.

    A retired marker is a child table holding only a text `retired` key. Conflicts name
    each name two or more modules claim, active or retired, with the modules. Each entry
    (`moxi.modules`' `Extension`) names its module (`.module`) and a TOML file in a
    package (`.target`, `package:file.toml`); `entries` stand in for the group (tests). A
    file that does not read is skipped and logged.
    """
    import logging
    from importlib import resources

    log = logging.getLogger("moxi.launcher")
    found: dict[str, list[Saved | Retired]] = {}
    for ep in _module_entries(entries):
        package, _, file = str(ep.target).partition(":")
        try:
            text = resources.files(package).joinpath(file).read_text(encoding="utf-8")
            data = tomllib.loads(text)
        except (OSError, ModuleNotFoundError, ValueError, tomllib.TOMLDecodeError) as exc:
            log.warning("module %s's child presets (%s) do not read: %s", ep.module,
                        ep.target, exc)
            continue
        tables = data.get(TABLE) if isinstance(data, dict) else None
        if not isinstance(tables, dict):
            log.warning("module %s's child presets (%s) hold no [child.NAME] table",
                        ep.module, ep.target)
            continue
        for name, values in tables.items():
            if isinstance(values, dict):
                if set(values) == {"retired"} and isinstance(values["retired"], str):
                    item: Saved | Retired = Retired(
                        name, values["retired"], str(ep.module))
                else:
                    item = Saved(name, MappingProxyType(dict(values)), str(ep.module))
                found.setdefault(name, []).append(item)
    by_name: dict[str, Saved] = {}
    retired: dict[str, Retired] = {}
    conflicts: dict[str, list[str]] = {}
    for name, saved in found.items():
        if len(saved) > 1:
            conflicts[name] = sorted(s.origin for s in saved)
        elif isinstance(saved[0], Retired):
            retired[name] = saved[0]
        else:
            by_name[name] = saved[0]
    return by_name, retired, conflicts


def shipped(entries: Iterable | None = None
            ) -> tuple[dict[str, Saved], dict[str, list[str]]]:
    """The active child presets installed modules ship and their name conflicts, as
    ``(active, conflicts)``.

    Each entry (`moxi.modules`' `Extension`) names its module (`.module`) and a TOML file
    in a package (`.target`, `package:file.toml`); `entries` stand in for the group
    (tests). A file that does not read is skipped and logged. Retired markers are not
    active presets.
    """
    active, _retired, conflicts = _read_shipped(entries)
    return active, conflicts


@dataclass(frozen=True)
class Catalogue:
    """Every child preset a launch can name: the user's, then the shipped, with the names
    two modules ship."""

    user: Mapping[str, Mapping[str, object]] = field(default_factory=dict)
    modules: Mapping[str, Saved] = field(default_factory=dict)
    retired: Mapping[str, Retired] = field(default_factory=dict)
    conflicts: Mapping[str, Sequence[str]] = field(default_factory=dict)

    @classmethod
    def of(cls, user: Mapping[str, Mapping[str, object]] | None,
           entries: Iterable | None = None) -> "Catalogue":
        mods, retired, conflicts = _read_shipped(entries)
        return cls(MappingProxyType(dict(user or {})), MappingProxyType(mods),
                   MappingProxyType(retired), MappingProxyType(conflicts))

    def names(self) -> list[str]:
        return sorted({*self.user, *self.modules, *self.conflicts})

    def saved(self, name: str) -> Saved:
        """The preset `name` as saved, before `from`: the user's, else the one module
        that ships it. Raises `ChildRefused` (`unknown-child`, `child-conflict`)."""
        if name in self.user:
            return Saved(name, MappingProxyType(dict(self.user[name])), USER)
        if name in self.conflicts:
            raise ChildRefused("child-conflict", name, f"child preset {name!r} is shipped "
                               f"by {' and '.join(self.conflicts[name])}",
                               f"save your own [child.{name}] to choose, or uninstall "
                               "all but one")
        if name in self.modules:
            return self.modules[name]
        if name in self.retired:
            marker = self.retired[name]
            raise ChildRefused(
                "retired-child", name,
                f"child preset {name!r} was retired by {marker.origin}", marker.text)
        raise ChildRefused("unknown-child", name, f"no child preset is named {name!r}",
                           "moxi launcher presets list shows them")

    def resolved(self, name: str) -> Saved:
        """The preset `name` with its `from` taken in, one level deep: the named preset's
        keys under its own, key by key, the `report` table's too."""
        own = self.saved(name)
        base_name = own.values.get("from")
        if base_name in (None, ""):
            return own
        if not isinstance(base_name, str):
            raise ChildRefused("child-key", name, f"from {base_name!r} is not a name",
                               "name a child preset")
        if base_name == name:
            raise ChildRefused("child-key", name, f"child.{name} starts from itself",
                               "name another child preset")
        try:
            base = self.saved(base_name)
        except ChildRefused as exc:
            hint = exc.hint
            if exc.code == "retired-child":
                hint = (f"{hint}; copy the keys child.{name} took from "
                        f"child.{base_name} into [child.{name}], then remove from")
            raise ChildRefused(exc.code, name, exc.problem, hint) from exc
        if base.values.get("from") not in (None, ""):
            raise ChildRefused("child-key", name, f"child.{name} starts from "
                               f"{base_name}, which starts from another; a child starts "
                               "from one preset only", f"copy child.{base_name}'s keys "
                               "into its own table")
        merged = merge(base.values, own.values)
        merged.pop("from", None)
        return Saved(name, MappingProxyType(merged), own.origin)


def merge(under: Mapping[str, object], over: Mapping[str, object]) -> dict[str, object]:
    """`over`'s keys over `under`'s, the `report` table merged key by key."""
    out = dict(under)
    for key, value in over.items():
        if key == "report" and isinstance(value, Mapping) \
                and isinstance(out.get("report"), Mapping):
            out["report"] = {**out["report"], **value}
        else:
            out[key] = value
    return out


# -- checking ----------------------------------------------------------------------------

def _type_problem(spec: KeySpec, value: object) -> str | None:
    if spec.check is not None:
        return spec.check(value)
    if spec.kind == _BOOL:
        return None if isinstance(value, bool) else "must be true or false"
    if spec.kind == _INT:
        if not isinstance(value, int) or isinstance(value, bool):
            return "must be a whole number"
        if spec.low is not None and value < spec.low or \
                spec.high is not None and value > spec.high:
            high = f" to {spec.high}" if spec.high is not None else " or more"
            return f"must be {spec.low}{high}"
        return None
    if spec.kind == _STR:
        return None if isinstance(value, str) else "must be text"
    if spec.kind == _ENUM:
        return None if value in spec.values else f"must be one of {', '.join(spec.values)}"
    if spec.kind == _LIST:
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            return "must be a list of text"
        if spec.values:
            bad = [v for v in value if v not in spec.values]
            if bad or not value:
                return f"must be a list of {', '.join(spec.values)}, not empty"
        return None
    return None


def _check_keys_all(name: str, values: Mapping[str, object], harness: str
                    ) -> tuple[dict, list[ChildRefused], set[str]]:
    """The child's keys checked, every key's refusal collected: `(settings, problems,
    refused)` where settings holds every key of `KEYS` and the report table at its
    value for the keys that check, rows the catalog rows it sets, and refused the
    dotted names of the keys that refused, whose settings hold their defaults."""
    from . import catalog

    settings: dict[str, object] = {k: _copy(s.default) for k, s in KEYS.items()}
    report: dict[str, object] = {k: _copy(s.default) for k, s in REPORT_KEYS.items()}
    explicit_report_keys: set[str] = set()
    rows: dict[str, object] = {}
    problems: list[ChildRefused] = []
    refused: set[str] = set()
    for key, value in values.items():
        if key == "report":
            if not isinstance(value, Mapping):
                problems.append(ChildRefused(
                    "child-key", name, "report must be a table",
                    f"write it as [child.{name}.report]"))
                refused.add("report")
                continue
            for rkey, rvalue in value.items():
                explicit_report_keys.add(rkey)
                spec = REPORT_KEYS.get(rkey)
                if spec is None:
                    problems.append(ChildRefused(
                        "child-key", name, f"report.{rkey} is no key a child's report "
                        "takes", "the keys are " + ", ".join(REPORT_KEYS)))
                    refused.add(f"report.{rkey}")
                    continue
                why = _type_problem(spec, rvalue)
                if why is not None:
                    problems.append(ChildRefused(
                        "child-key", name, f"report.{rkey} {why}",
                        f"fix report.{rkey} in child.{name}"))
                    refused.add(f"report.{rkey}")
                    continue
                if rkey == "checklist" and rvalue:
                    bad = _checklist_problems(name, rvalue)
                    if bad:
                        problems.extend(bad)
                        refused.add("report.checklist")
                        continue
                report[rkey] = _copy(rvalue)
            continue
        if key == TABLE:
            if _nested_problem(value):
                problems.append(ChildRefused(
                    "child-key", name, "child must be a table of child tables",
                    f"write each as [child.{name}.child.NAME]"))
                refused.add(TABLE)
            continue
        form = ROW_FORMS.get(key)
        if form is not None and isinstance(value, list):
            why = _type_problem(form, value)
            if why is not None:
                problems.append(ChildRefused(
                    "child-key", name, f"{key} {why}",
                    f"write it as {key} = [18, 19] in child.{name}"))
                refused.add(key)
            else:
                rows[key] = _slot_list(value)
            continue
        spec = KEYS.get(key)
        if spec is not None:
            why = _type_problem(spec, value)
            if why is not None:
                problems.append(ChildRefused("child-key", name, f"{key} {why}",
                                             f"fix {key} in child.{name}"))
                refused.add(key)
                continue
            settings[key] = _copy(value)
            continue
        found = catalog.row(harness, key)
        if found is None or found.retired is not None:
            problems.append(ChildRefused(
                "child-key", name, f"{key} is no key a child takes",
                "moxi launcher catalog lists the rows a child may set beside its own "
                "keys"))
            refused.add(key)
            continue
        try:
            rows[key] = found.check(value)
        except Refused as exc:
            problems.append(ChildRefused("child-key", name, f"{key}: {exc.problem}",
                                         exc.hint))
            refused.add(key)
    if "checklist" not in explicit_report_keys \
            and settings["parent_replies"] in ("feed", "feed-and-wait"):
        report["checklist"] = ["assumptions", "claims"]
    settings["report"] = report
    settings["rows"] = rows
    return settings, problems, refused


def _nested_problem(value: object) -> bool:
    """Whether a `child` key is not a table of child tables, each named as a preset is."""
    return not isinstance(value, Mapping) or not all(
        isinstance(k, str) and _PRESET_NAME.fullmatch(k) and isinstance(v, Mapping)
        for k, v in value.items())


def _slot_list(value: list) -> list[str] | None:
    """A `slot` list's numbers as text, in order; None unless it is a list, not empty, of
    whole slot numbers (1-999), given as numbers or digits."""
    out: list[str] = []
    for item in value:
        if isinstance(item, bool):
            return None
        if isinstance(item, str) and item.isascii() and item.isdigit():
            item = int(item)
        if not isinstance(item, int) or not 1 <= item <= 999:
            return None
        out.append(str(item))
    return out or None


def _check_keys(name: str, values: Mapping[str, object], harness: str) -> dict:
    """The child's keys checked: `(settings, rows)` where settings holds every key of
    `KEYS` and the report table at its value, and rows the catalog rows it sets.
    Raises the first `ChildRefused` a key meets."""
    settings, problems, _refused = _check_keys_all(name, values, harness)
    if problems:
        raise problems[0]
    return settings


def runs_children(harness: object) -> bool:
    """Whether a launch on `harness` may run children: false for one in `NO_CHILDREN`."""
    return harness not in NO_CHILDREN


def _copy(value):
    return list(value) if isinstance(value, list) else value


def check_child(name: str, values: Mapping[str, object], harness: str, *,
                available: Callable[[str], bool], conditions: Callable[[str], bool],
                parent: bool = True, caller: bool = False,
                has_parent_name: bool | None = None,
                origin: str = USER, briefs: Callable[[str], bool] | None = None,
                has_reference_kind: Callable[[str], bool] | None = None) -> Child:
    """One child's resolved values checked for a launch on `harness`. `available(module)`
    says whether a module is installed, `conditions(name)` whether a catalog condition
    holds here; `parent` whether the launch has a parent session, `caller` whether a
    caller launched it; `has_parent_name` whether its parent launch has a comms name,
    or None when no launch is being resolved; `briefs(name)` whether a brief builder is
    registered under `name` (`registered`, when None); `has_reference_kind(name)` whether
    turns or an installed module provides a report reference kind
    (`registered_reference_kinds`, when None). Raises `ChildRefused`."""
    from . import catalog

    problems = check_child_problems(
        name, values, harness, available=available, conditions=conditions,
        parent=parent, caller=caller, has_parent_name=has_parent_name, origin=origin,
        briefs=briefs, has_reference_kind=has_reference_kind)
    if problems:
        raise problems[0]
    return Child(name, MappingProxyType(_check_keys(name, values, harness)), origin)


def check_child_problems(name: str, values: Mapping[str, object], harness: str, *,
                         available: Callable[[str], bool],
                         conditions: Callable[[str], bool],
                         parent: bool = True, caller: bool = False,
                         has_parent_name: bool | None = None,
                         origin: str = USER, briefs: Callable[[str], bool] | None = None,
                         has_reference_kind: Callable[[str], bool] | None = None
                         ) -> list[ChildRefused]:
    """Every refusal `check_child` meets for one child's resolved values, in the order
    `check_child` meets them: each key's refusal, then each rule between keys. The
    arguments say what they say for `check_child`. Every rule between keys runs on
    every key it reads that checked on its own; it is skipped only where it would
    read a key that refused, whose setting holds its default."""
    from . import catalog

    settings, problems, refused_keys = _check_keys_all(name, values, harness)
    rows = settings["rows"]
    report = settings["report"]

    def reads_refused(*keys: str) -> bool:
        for key in keys:
            if key in refused_keys or key.startswith("report.") \
                    and "report" in refused_keys:
                return True
        return False

    def refuse(code: str, problem: str, hint: str) -> None:
        problems.append(ChildRefused(code, name, problem, hint))

    child_harness = str(rows.get("harness") or harness)
    no_children = harness if not runs_children(harness) else (
        child_harness if not reads_refused("harness") and not runs_children(child_harness)
        else None)
    if no_children is not None:
        from moxi.harnesses import display_name

        refuse(
            "child-needs",
            f"child.{name} cannot run on {display_name(no_children)} because child "
            "presets are available only on Claude Code",
            _hint_leave_out(name),
        )
    ways = [k for k in ("brief", "brief_file", "brief_from")
            if k not in refused_keys and settings[k]]
    if len(ways) > 1:
        refuse("child-key", f"the brief is set two ways ({', '.join(ways)})",
               "keep one of them")
    if not reads_refused("brief_add", "brief", "brief_file", "brief_from") \
            and str(settings["brief_add"]).strip() and not ways:
        refuse("child-key", "brief_add has no brief to add to",
               "set brief, brief_file or brief_from, or drop brief_add")
    if not reads_refused("brief_from") and settings["brief_from"] \
            and not _BRIEF_FROM.fullmatch(str(settings["brief_from"])):
        refuse("child-key", f"brief_from {settings['brief_from']!r} must be "
               "<module>.<name>", "name a module's brief builder")
    if not reads_refused("start") and settings["start"] == "fork":
        for key in sorted(FORK_UNUSED):
            if key in values and not reads_refused(key):
                refuse("child-key", f"a fork takes no {key}: it carries the session's "
                       "own conversation", f"drop {key}, or set start = \"fresh\"")
    if not reads_refused("start") and settings["start"] == "fork":
        for row_name in rows:
            found = catalog.row(harness, row_name)
            if found is not None and found.fork != "own" and row_name not in FORK_ROWS:
                refuse("child-fork-row", f"a fork copies {row_name} from its parent, "
                       "so it reads the parent's prompt cache",
                       f"drop {row_name}, or set start = \"fresh\"")
    child_name = str(settings["name"] or name)
    to = report["to"]
    if not reads_refused("name", "route", "report.to") \
            and to == "parent" and settings["route"] == "session" \
            and not NAME_FORM.fullmatch(child_name):
        refuse("child-key", f"name {child_name!r} can't be a comms sender's word",
               "use lower-case letters and digits, starting with a letter")
    if not reads_refused("report.to") and to == "caller" and not caller:
        refuse("child-no-caller", f"child.{name} reports to its caller, and only a "
               "caller's launch_child has one", _hint_leave_out(name))
    if not reads_refused("report.to") and to == "parent" and not parent:
        refuse("child-no-parent", f"child.{name} reports to its parent, and this launch "
               "has no parent session",
               "launch it from a session, or set report.to to caller or none")
    if not reads_refused("report.to", "route") and to == "parent" \
            and settings["route"] == "session" and has_parent_name is False:
        refuse("child-no-parent-name",
               f"child.{name} reports to its parent through comms, but this launch has "
               "no comms name for the report to reach",
               f"give the launch a comms name with --identity NAME, or leave the child "
               f"out with --leave-out {LEAVE_OUT_PREFIX}{name}")
    for key, values_not_yet in NOT_YET.items():
        if key in refused_keys:
            continue
        if key == "context" and key not in values or key == "delivery" and to == "none":
            continue
        if key == "delivery" and reads_refused("report.to"):
            continue
        if settings[key] in values_not_yet:
            refuse("not-yet", f"{key} = {settings[key]!r} is not built yet",
                   _hint_leave_out(name))
    if not reads_refused("route", "lifetime") and settings["route"] == "subagent" \
            and settings["lifetime"] == "with-parent":
        refuse("not-yet", "lifetime = 'with-parent' is not built yet on the subagent "
               "route, whose child ends with its round",
               "set lifetime = \"until-report\", or route = \"session\"")
    if not reads_refused("refire", "lifetime", "harness") \
            and settings["refire"] == "feed" \
            and settings["lifetime"] == "until-report" \
            and not can_steer(child_harness):
        refuse("not-yet", f"refire = 'feed' is not built yet on {child_harness}, where "
               "turns cannot steer a running turn", _hint_leave_out(name))
    if not reads_refused("parent_replies") \
            and settings["parent_replies"] != "none" \
            and "reply-text" not in _adapter_capabilities(harness):
        refuse("not-yet", f"parent_replies = {settings['parent_replies']!r} is not built "
               f"yet on {harness}, where turns cannot read the turn's text",
               _hint_leave_out(name))
    if not reads_refused("late_report") and settings["late_report"] == "wake" \
            and "after-tool" not in _adapter_capabilities(harness):
        refuse("not-yet", f"late_report = 'wake' is not built yet on {harness}, where "
               "turns cannot add context to a tool result", _hint_leave_out(name))
    if not reads_refused(parent_refuse.KEY) and settings[parent_refuse.KEY]:
        try:
            parent_refuse.check(settings[parent_refuse.KEY], harness)
        except parent_refuse.ParentRefuseRefused as exc:
            refuse(exc.code, f"{parent_refuse.KEY}: {exc.problem}", exc.hint)
    if not reads_refused("route") and settings["route"] == "subagent" \
            and harness != "claude":
        refuse("child-needs", f"child.{name} runs as a subagent, and {harness} offers "
               "no fork request for one", _hint_leave_out(name))
    if not reads_refused("route", "start") and settings["route"] == "subagent" \
            and rows:
        runnable = set(_SUBAGENT_ROWS)
        if settings["start"] == "fresh":
            runnable.add("model")
        unsupported = sorted(set(rows) - runnable)
        if unsupported:
            refuse(
                "child-needs",
                f"child.{name} runs as a subagent, which has no launch of its own "
                f"to set its {', '.join(unsupported)} setting on",
                "drop that setting, or use route = \"session\"",
            )
    if not reads_refused("hold", "report.to") \
            and settings["hold"] == "until-report" and to == "none":
        refuse("child-key", "a hold until the report needs a report",
               "set report.to, or another hold")
    for module, why in needs(settings):
        if not available(module):
            refuse("child-needs", f"child.{name} needs {module}: {why}",
                   f"install moxi-{module}, " + _hint_leave_out(name))
    kinds = registered_reference_kinds() if has_reference_kind is None else None
    if not reads_refused("report.references"):
        for kind in report["references"]:
            known = kind in kinds if kinds is not None else bool(
                has_reference_kind and has_reference_kind(str(kind)))
            if not known:
                refuse("child-key", f"report.references names {kind!r}, but no installed "
                       "module provides that reference kind",
                       "install the module that provides it, or remove it from "
                       "report.references")
    if not reads_refused("route", "target") and settings["route"] != "subagent" \
            and target_here(settings, available=lambda _module: True,
                            conditions=conditions) is None:
        # A slots module that isn't installed is refused by the needs above.
        refuse("child-needs", f"child.{name} runs in a slot, and slots don't run here",
               "add headless after slot in target, " + _hint_leave_out(name))
    brief_from = str(settings["brief_from"])
    if not reads_refused("brief_from") and brief_from \
            and not (briefs or registered)(brief_from):
        refuse("child-key", f"no brief builder is registered as {brief_from!r}",
               f"upgrade the module {brief_from.split('.')[0]}, or set brief or "
               "brief_file")
    if not reads_refused("report.to"):
        try:
            _check_tools(name, harness, settings)
        except ChildRefused as exc:
            problems.append(exc)
    try:
        _check_run_limit(name, harness, settings)
    except ChildRefused as exc:
        problems.append(exc)
    return problems


def registered_reference_kinds(entries: Iterable | None = None) -> frozenset[str]:
    """Report reference kinds turns and installed modules provide."""
    if entries is None:
        from moxi import modules

        entries = modules.extensions(REFERENCE_KINDS_GROUP)
    return frozenset({"path", *(str(entry.name) for entry in entries)})


def tool_rows(settings: Mapping[str, object],
              parent: Mapping[str, object] | None = None) -> dict[str, object]:
    """The tool-limit rows a child runs with: its own; for a fork that sets none, the
    ones it copies from its parent's recorded values `parent`. A child that owes a report
    has the report command added to a limited list (`tool_limit.with_report`); a child
    with no limit is left with none."""
    from . import tool_limit

    keys = (tool_limit.LIMIT, tool_limit.LIST)
    rows = settings.get("rows") or {}
    own = {k: rows[k] for k in keys if k in rows}
    if not own and parent is not None and str(settings.get("start") or "fork") == "fork":
        own = {k: parent[k] for k in keys if k in parent}
    report = settings.get("report") or {}
    if report.get("to") in ("parent", "caller"):
        own = tool_limit.with_report(own)
    return own


def _run_limit_value(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    return None


def _parent_run_limit(parent: Mapping[str, object]) -> object:
    if "run_limit_s" in parent:
        return parent.get("run_limit_s")
    for key in ("rows", "values"):
        nested = parent.get(key)
        if isinstance(nested, Mapping) and "run_limit_s" in nested:
            return nested.get("run_limit_s")
    return None


def report_life_s(settings: Mapping[str, object],
                  parent: Mapping[str, object] | None = None) -> float | None:
    """A reporting child's open-invocation bound from launch: the positive
    ``run_limit_s`` it actually runs under plus ``report_grace_s``; None when it
    owes no report or has no seconds limit. A fork with no ``run_limit_s`` row of
    its own runs under its parent's, so `parent` (the parent launch's values)
    gives that limit; a fresh child and a fork that sets its own row, zero
    included, do not inherit it."""
    report = settings.get("report")
    if not isinstance(report, Mapping) or report.get("to") == "none":
        return None
    rows = settings.get("rows") or {}
    if "run_limit_s" in rows:
        limit = _run_limit_value(rows.get("run_limit_s"))
    elif parent is not None and str(settings.get("start") or "fork") == "fork":
        limit = _run_limit_value(_parent_run_limit(parent))
    else:
        limit = None
    if limit is None or limit <= 0:
        return None
    return float(limit) + float(settings.get("report_grace_s", 60))


def _check_tools(name: str, harness: str, settings: Mapping[str, object]) -> None:
    from . import tool_limit

    try:
        tool_limit.refuse(harness, tool_rows(settings))
    except Refused as exc:
        raise ChildRefused(getattr(exc, "code", "child-key"), name,
                           f"{exc.row}: {exc.problem}", exc.hint) from exc


def _check_run_limit(name: str, harness: str, settings: Mapping[str, object]) -> None:
    """Refuse a child's run limit where one of its places would not enforce it: a session
    child each `target` it may land on, a subagent its parent's attended session."""
    from . import run_limit

    rows = dict(settings.get("rows") or {})
    places = list(settings.get("target") or ()) if settings.get("route") == "session" \
        else []
    try:
        for place in places or [None]:
            run_limit.refuse(harness, {**rows, "target": place} if place else rows)
    except Refused as exc:
        raise ChildRefused(getattr(exc, "code", "child-key"), name,
                           f"{exc.row}: {exc.problem}", exc.hint) from exc


def needs(settings: Mapping[str, object]) -> list[tuple[str, str]]:
    """The modules a child's settings need, each with why: derived from its keys, then
    its own `requires`."""
    report = settings.get("report") or {}
    out: list[tuple[str, str]] = []
    if report.get("to") == "parent" and settings.get("route") == "session":
        out.append(("comms", "its report reaches its parent through comms"))
    if report.get("to") in ("parent", "caller"):
        out.append(("turns", "turns checks its report"))
    if settings.get("trigger") == "prompt-submit":
        out.append(("turns", "turns fires it at each prompt"))
    if settings.get("hold") != "none":
        out.append(("turns", "turns holds the prompt"))
    if (settings.get("rows") or {}).get("tool_limit") in ("read-only", "listed"):
        out.append(("turns", "turns' guard enforces its tool limit"))
    if any((settings.get("rows") or {}).get(name) for name in
           ("run_limit_s", "run_limit_calls")):
        out.append(("turns", "turns' guard enforces its run limit"))
    if settings.get(parent_refuse.KEY):
        out.append(("turns", "turns' guard enforces its parent refusals"))
    if settings.get("route") == "subagent":
        out.append(("turns", "turns' runner runs it as a subagent"))
    targets = list(settings.get("target") or ())
    if settings.get("route") != "subagent" and "slot" in targets \
            and "headless" not in targets:
        out.append(("slots", "it runs in a slot"))
    found = _BRIEF_FROM.fullmatch(str(settings.get("brief_from") or ""))
    if found:
        out.append((found.group(1), f"its brief comes from {settings['brief_from']}"))
    for module in settings.get("requires") or ():
        out.append((str(module), "the child preset requires it"))
    return list(dict.fromkeys(out))


def target_here(settings: Mapping[str, object], *, available: Callable[[str], bool],
                conditions: Callable[[str], bool]) -> str | None:
    """The first of a session child's `target` list that can run here, or None when none
    can: `slot` where slots is installed and slots run here (`slots-here`), `headless`
    on every system. So `["slot", "headless"]` is a slot where slots run and headless
    elsewhere."""
    for place in settings.get("target") or ():
        if place == "headless":
            return "headless"
        if place == "slot" and available("slots") and conditions("slots-here"):
            return "slot"
    return None


# -- the brief ---------------------------------------------------------------------------

#: How long a brief builder may run for a child that holds nothing.
BRIEF_BOUND_S = 30.0
#: How a brief's build ends: a brief, the builder's decline, or a launch that failed.
BUILT, DECLINED, LAUNCH_FAILED = "built", "declined", "launch-failed"


@dataclass(frozen=True)
class BriefFacts:
    """What a brief builder is called with: the trigger's facts. `prompt` is the prompt's
    text, `session` the parent's session id, `cwd` its starting folder, `child` the
    child's name; `recent_turns` when the child asks for them, and `caller_text` for a
    launch with no parent. `later_ok` says the firing can steer a later part of the
    brief into the child, so a builder may return its first text and the rest apart."""

    prompt: str
    session: str | None
    harness: str
    cwd: str
    child: str
    recent_turns: tuple = ()
    caller_text: str | None = None
    fire_heading: str = FIRE_HEADING
    later_ok: bool = False


@dataclass(frozen=True)
class Brief:
    """A brief's build: `outcome` `built` (with `text`), `declined` (the builder returned
    None: no child this time), or `launch-failed` (with `reason`). `later`, for a
    builder that gave its brief in two parts, builds the rest (`later_text`)."""

    outcome: str
    text: str | None = None
    reason: str | None = None
    later: Callable[[], object] | None = None


def _brief_entries(entries: Iterable | None) -> list:
    if entries is not None:
        return list(entries)
    from moxi import modules

    return list(modules.extensions(BRIEFS_GROUP))


def builders(entries: Iterable | None = None) -> dict:
    """The brief builders installed modules register in `BRIEFS_GROUP`, by entry name
    (`<module>.<name>`, `memory.recall`). `entries` stand in for the group (tests)."""
    return {str(ep.name): ep for ep in _brief_entries(entries)
            if _BRIEF_FROM.fullmatch(str(ep.name))}


def registered(name: str) -> bool:
    """Whether a brief builder is registered as `name`."""
    return name in builders()


def brief_bound_s(settings: Mapping[str, object]) -> float:
    """How long a child's brief may take to build: its hold's cap while it holds the
    prompt, else `BRIEF_BOUND_S`."""
    if settings.get("hold") != "none":
        return float(settings.get("hold_cap_s") or BRIEF_BOUND_S)
    return BRIEF_BOUND_S


def build_brief(child: Child, facts: BriefFacts, *, entries: Iterable | None = None,
                bound_s: float | None = None) -> Brief:
    """The child's brief for one firing: its `brief`, its `brief_file` read, or its
    `brief_from` builder called with `facts` and bounded by `bound_s`
    (`brief_bound_s`), with the child's `brief_add` and then the fire text
    (`facts.prompt`) below it (`with_fire_text`). A builder that returns None
    declines; one that raises, overruns or returns no text fails the launch, and
    is logged. A builder called with
    `facts.later_ok` that returns a pair gives the first text, which takes the
    `brief_add` and the fire text, and `later`. Never raises."""
    got = _brief(child, facts, entries=entries, bound_s=bound_s)
    if got.outcome != BUILT:
        return got
    return Brief(BUILT, with_fire_text(got.text or "", facts.prompt, child.settings,
                                       heading=facts.fire_heading), later=got.later)


def with_fire_text(brief: str, text: str, settings: Mapping[str, object], *,
                   heading: str = FIRE_HEADING) -> str:
    """`brief` with the child's `brief_add` below it after a blank line, when it sets
    one, and the fire text `text` below that, after a blank line and `heading`. The fire
    text is left out when it is empty, when the child is a fresh one whose context puts
    it ahead of the brief (`first_turn`), or when the brief is a `brief_from` builder's
    that quotes it (`quotes_fire_text`); whether it quotes it is read from the
    builder's text alone, never from `brief_add`. A `brief` or `brief_file` brief that
    happens to contain the text still gets it below."""
    added = str(settings.get("brief_add") or "").strip()
    head = f"{brief.rstrip()}\n\n{added}" if added else brief
    if not text:
        return head
    if settings.get("start") == "fresh" and settings.get("context") in _CONTEXT_HOLDS_TEXT:
        return head
    from_builder = not settings.get("brief") and not settings.get("brief_file")
    if from_builder and quotes_fire_text(brief, text):
        return head
    return f"{head.rstrip()}\n\n{heading}\n{text}"


def _calls(value: object) -> int:
    """A `parent_reminder_calls` value as a count: 0 for anything but a whole number."""
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def reminder_calls(settings: Mapping[str, object]) -> int:
    """How many main-loop tool calls of a turn come between the child's parent reminders
    on tool calls: 0 when it adds none there (no `parent_reminder` text, or no count)."""
    if not settings.get("parent_reminder"):
        return 0
    return max(_calls(settings.get("parent_reminder_calls")), 0)


#: The start list entry the launcher's `start` row answers under: its module's name.
START_ENTRY = "launcher"


def parent_instructions(kids: Iterable[Mapping[str, object]]) -> str:
    """The `parent_instructions` of `kids` (each a child's settings) that set any, one
    after another on lines of their own: the kept text the launcher's `start` row gives
    the parent. Empty when none does."""
    return "\n".join(str(kid.get("parent_instructions")) for kid in kids
                     if kid.get("parent_instructions"))


def _turns_api():
    found = modules.load("turns")
    return found.api if found.ok and found.api is not None else None


#: The names a turns that keeps start text whole has: an older turns, which shares every
#: start answer, has neither.
KEPT_NAMES = (
    "KeptText",
    "SMALLEST_START_CHARS",
)

#: What `presets check` and `preview` say in place of the start figures when turns is too
#: old to keep `parent_instructions` whole.
TURNS_TOO_OLD = ("turns here is too old to keep parent_instructions whole: it shares them "
                 "with the other start entries and may cut them; no start figures are "
                 "shown")


def kept_api():
    """turns' API when it keeps start text whole (`KEPT_NAMES`); None without turns, or
    with an older turns, which takes `parent_instructions` as plain start text."""
    api = _turns_api()
    return api if api is not None and all(hasattr(api, n) for n in KEPT_NAMES) else None


def turns_too_old() -> bool:
    """Whether the turns here is too old to keep start text whole (`TURNS_TOO_OLD`)."""
    return _turns_api() is not None and kept_api() is None


def smallest_start_chars() -> int | None:
    """The smallest start total turns gives any harness, in characters; None without
    turns, when no start context reaches a session at all, or with a turns too old to
    say."""
    api = kept_api()
    return None if api is None else int(api.SMALLEST_START_CHARS)


def _off(names: Iterable[str]) -> dict[str, tuple[str, ...]]:
    """What turns' `start_plan` is passed for the start texts `names` leaves out: nothing
    for none, or with a turns that takes no such list and so gives every text."""
    from . import start_text

    found = tuple(names)
    return {"off": found} if found and start_text.turns_takes_it() else {}


def start_plan(harness: str, kids: Iterable[Child], *,
               env: Mapping[str, str] | None = None, off: Iterable[str] = ()):
    """turns' start plan for a session of `harness` whose launch turns `kids` on, their
    `parent_instructions` taken off its total first as the launcher's kept text; None
    without turns, with a turns too old to keep text whole, or when no child sets
    `parent_instructions`. A harness turns does not know reads as the smallest total
    turns gives any harness, with no entries. `off` names the start texts the launch goes
    without (`start_text.names`), which take no room."""
    kept = parent_instructions(kid.settings for kid in kids)
    if not kept:
        return None
    return kept_start_plan(harness, len(kept), env=env, off=off)


def kept_start_plan(harness: str, kept_chars: int, *,
                    env: Mapping[str, str] | None = None, off: Iterable[str] = ()):
    """Turns' start plan reserving `kept_chars` for the launcher's entry."""
    api = kept_api()
    if api is None:
        return None
    try:
        return api.start_plan(harness, env, kept_chars={START_ENTRY: kept_chars},
                              **_off(off))
    except ValueError:
        least = int(api.SMALLEST_START_CHARS)
        return api.StartPlan(harness, least, 0, least, (), ())


def kept_room(plan, *, env: Mapping[str, str] | None = None,
              off: Iterable[str] = ()) -> int:
    """The most kept text the launcher's start entry holds whole in `plan` (from
    `start_plan`, with the same `off`): its total less the separator turns puts before the
    entry when it is not first of the texts the launch gets. The total when the plan has
    no such entry."""
    api = kept_api()
    if api is None or not any(e.name == START_ENTRY for e in plan.entries):
        return plan.total
    full = api.start_plan(plan.harness, env, kept_chars={START_ENTRY: plan.total},
                          **_off(off))
    return next((e.kept_chars for e in full.entries if e.name == START_ENTRY),
                plan.total)


def start_warnings(kids: Sequence[Child], total: int,
                   room: int | None = None) -> tuple[str, ...]:
    """Warnings for the children one launch turns on, against the start total `total` of
    its harness, of which `room` (`kept_room`, `total` when None) holds the launcher's
    kept text: their `parent_instructions` together pass that room, so turns cuts them
    and the other start entries get no room; or they take more than half of the total,
    which leaves each other start entry less than half the room it has without them."""
    kept = len(parent_instructions(kid.settings for kid in kids))
    room = total if room is None else room
    if not kept or total <= 0:
        return ()
    if kept > room:
        where = (f"the {total}-character start context" if room == total
                 else f"the {room} characters the {total}-character start context holds "
                      "for them")
        return (f"the children's parent_instructions together are {kept} characters, "
                f"{kept - room} over {where}; turns cuts them there, and the other start "
                "entries get no room",)
    if kept * 2 > total:
        return (f"the children's parent_instructions together take {kept} of the "
                f"{total}-character start context, leaving {room - kept} for every "
                "other start entry",)
    return ()


def seat_start(harness: str, kids: Sequence[Child], *,
               env: Mapping[str, str] | None = None, off: Iterable[str] = ()):
    """The start plan of a launch of `harness` that turns `kids` on (`start_plan`) and
    the warnings `presets check` and `preview` give for it: `start_warnings`, or
    `TURNS_TOO_OLD` alone, with no plan, when turns is too old to keep text whole. `off`
    names the start texts the launch goes without; `presets check` passes none, since it
    judges the whole start list."""
    off = tuple(off)
    if not parent_instructions(kid.settings for kid in kids):
        return None, ()
    plan = start_plan(harness, kids, env=env, off=off)
    if plan is None:
        return None, ((TURNS_TOO_OLD,) if turns_too_old() else ())
    return plan, start_warnings(kids, plan.total, kept_room(plan, env=env, off=off))


def warnings(child: Child) -> tuple[str, ...]:
    """Warnings for one resolved child. A `parent_reminder_calls` count with no
    `parent_reminder` text has nothing to add. `refire` has no effect on a child that already
    takes each firing as its next turn (`lifetime = "with-parent"`). Parent replies use
    the feed queue and have no effect without `refire = "feed"`. turns reads
    `late_report` only for a `with-prompt` firing, and hands a `while-running` child's
    findings to its parent in plain view. `parent_instructions` longer than the smallest
    start total turns gives any harness are cut on some harness."""
    found = []
    if not child.settings.get("parent_reminder") \
            and _calls(child.settings.get("parent_reminder_calls")) > 0:
        found.append("parent_reminder_calls has no effect without parent_reminder; there "
                     "is no text to add to the parent's tool calls")
    instructions = len(parent_instructions([child.settings]))
    least = smallest_start_chars() if instructions else None
    if least is not None and instructions > least:
        found.append(f"parent_instructions are {instructions} characters, "
                     f"{instructions - least} over the smallest start context turns gives "
                     f"a harness ({least} characters); turns cuts them there")
    if child.settings.get("lifetime") == "with-parent" \
            and child.settings.get("refire") != "replace":
        found.append("refire has no effect with lifetime = \"with-parent\"; each firing "
                     "is already handed to the running child")
    if child.settings.get("parent_replies") != "none" \
            and child.settings.get("refire") != "feed":
        found.append("parent_replies has no effect without refire = \"feed\"; no feed "
                     "queue exists to receive the replies")
    while_running = child.settings.get("delivery", "while-running") == "while-running"
    report = child.settings.get("report") or {}
    if while_running and child.settings.get("late_report", "at-once") != "at-once":
        found.append("late_report has no effect with delivery = \"while-running\"; only "
                     "a with-prompt firing's report or finding goes where it says")
    if while_running and report.get("to") == "parent" and report.get("stream_findings"):
        found.append("stream_findings with delivery = \"while-running\" hands each "
                     "finding to the parent in plain view; only a with-prompt firing's "
                     "findings go where late_report says")
    return tuple(found)


def warning_hint(problem: str) -> str:
    """The setting change that resolves one of `warnings`' or `start_warnings`'
    problems."""
    if problem.startswith("parent_reminder_calls"):
        return "set parent_reminder, or leave parent_reminder_calls out"
    if problem.startswith("parent_instructions"):
        return "shorten parent_instructions"
    if problem.startswith("the children's parent_instructions"):
        return "shorten the children's parent_instructions, or turn one of them off here"
    if problem == TURNS_TOO_OLD:
        return "update moxi-turns"
    if problem.startswith("late_report"):
        return "set delivery = \"with-prompt\", or leave late_report out"
    if problem.startswith("parent_replies"):
        return "set refire = \"feed\", or parent_replies = \"none\""
    if problem.startswith("stream_findings"):
        return "set delivery = \"with-prompt\", or stream_findings = false"
    return "set refire = \"replace\", or lifetime = \"until-report\""


def quotes_fire_text(brief: str, text: str) -> bool:
    """Whether `brief` quotes the fire text `text` word for word on lines of its own: it
    starts a line of the brief and ends one, with only spaces or tabs beside it there.
    Met inside a line (a short text that is a word of the brief), or with its spacing
    changed, it is not quoted."""
    return re.search(rf"(?:\A|\n)[ \t]*{re.escape(text)}[ \t]*(?:\r?\n|\Z)",
                     brief) is not None


def _brief(child: Child, facts: BriefFacts, *, entries: Iterable | None,
           bound_s: float | None) -> Brief:
    import logging
    from pathlib import Path

    log = logging.getLogger("moxi.launcher")
    settings = child.settings
    if settings.get("brief"):
        return Brief(BUILT, str(settings["brief"]))
    if settings.get("brief_file"):
        try:
            return Brief(BUILT, Path(str(settings["brief_file"])).expanduser()
                         .read_text(encoding="utf-8"))
        except OSError as exc:
            log.warning("child %s: its brief_file does not read: %s", child.name, exc)
            return Brief(LAUNCH_FAILED, reason=f"brief_file does not read: {exc}")
    name = str(settings.get("brief_from") or "")
    if not name:
        return Brief(LAUNCH_FAILED, reason="the child has no brief")
    entry = builders(entries).get(name)
    if entry is None:
        return Brief(LAUNCH_FAILED, reason=f"no brief builder is registered as {name!r}")
    bound_s = brief_bound_s(settings) if bound_s is None else bound_s
    return _call_bounded(child.name, name, entry, facts, bound_s, log)


def _call_bounded(child: str, name: str, entry, facts: BriefFacts, bound_s: float,
                  log) -> Brief:
    import threading

    done: dict[str, object] = {}

    def call() -> None:
        try:
            done["text"] = entry.load()(facts)
        except Exception as exc:  # noqa: BLE001 - a builder's failure fails one launch
            done["error"] = exc

    worker = threading.Thread(target=call, name=f"brief-{child}", daemon=True)
    worker.start()
    worker.join(bound_s)
    if worker.is_alive():
        log.warning("child %s: brief builder %s ran past %.0f s", child, name, bound_s)
        return Brief(LAUNCH_FAILED, reason=f"the brief builder {name} ran past "
                                           f"{bound_s:.0f} s")
    if "error" in done:
        log.warning("child %s: brief builder %s failed: %s", child, name, done["error"])
        return Brief(LAUNCH_FAILED, reason=f"the brief builder {name} failed: "
                                           f"{done['error']}")
    text = done.get("text")
    if text is None:
        return Brief(DECLINED)
    later = None
    if isinstance(text, tuple) and len(text) == 2 and callable(text[1]):
        if not facts.later_ok:
            log.warning("child %s: brief builder %s gave a later part this firing can't "
                        "steer in", child, name)
            return Brief(LAUNCH_FAILED, reason=f"the brief builder {name} gave a later "
                                               "part this firing can't steer in")
        text, later = text
    if not isinstance(text, str) or not text.strip():
        log.warning("child %s: brief builder %s gave no text", child, name)
        return Brief(LAUNCH_FAILED, reason=f"the brief builder {name} gave no text")
    return Brief(BUILT, text, later=later)


#: What a child is sent as the rest of its brief when the later part gave nothing.
LATER_NOTHING = ("The search behind the rest of your brief found nothing. Go on "
                 "without it.")


def later_text(child: str, later: Callable[[], object], bound_s: float) -> str:
    """The rest of a brief in two parts: what `later` returns, run bounded by `bound_s`;
    `LATER_NOTHING` when it raises, overruns or returns no text. Never raises."""
    import logging
    import threading

    log = logging.getLogger("moxi.launcher")
    done: dict[str, object] = {}

    def call() -> None:
        try:
            done["text"] = later()
        except Exception as exc:  # noqa: BLE001 - a later part that fails sends nothing
            done["error"] = exc

    worker = threading.Thread(target=call, name=f"brief-later-{child}", daemon=True)
    worker.start()
    worker.join(bound_s)
    if worker.is_alive():
        log.warning("child %s: the rest of its brief ran past %.0f s", child, bound_s)
        return LATER_NOTHING
    if "error" in done:
        log.warning("child %s: the rest of its brief failed: %s", child, done["error"])
        return LATER_NOTHING
    text = done.get("text")
    if not isinstance(text, str) or not text.strip():
        return LATER_NOTHING
    return text


def session_name(child: str, parent: str) -> str:
    """A session child's session name: `<child>-<parent's session name>`, cleaned and cut
    as every session name is (`names.clean`)."""
    from . import names

    return names.clean(f"{child}-{parent}" if parent else child)


# -- a launch's children -----------------------------------------------------------------

def nested(table: Mapping[str, object] | None) -> dict[str, Mapping[str, object]]:
    """The nested child tables of a preset or `[defaults]`: name to its keys."""
    held = (table or {}).get(TABLE)
    if not isinstance(held, Mapping):
        return {}
    return {name: (value if isinstance(value, Mapping) else {})
            for name, value in held.items()}


def reports_to_caller(values: Mapping[str, object]) -> bool:
    """Whether a child's values send its report to the caller that launched it."""
    report = values.get("report")
    return isinstance(report, Mapping) and report.get("to") == "caller"


def resolve_on(cat: Catalogue, *, harness: str,
               defaults: Mapping[str, Mapping[str, object]] | None = None,
               preset: Mapping[str, Mapping[str, object]] | None = None,
               typed: Sequence[str] = (), left_out: Sequence[str] = (),
               available: Callable[[str], bool], conditions: Callable[[str], bool],
               parent: bool = True,
               has_parent_name: bool | None = None,
               briefs: Callable[[str], bool] | None = None) -> list[Child]:
    """The children on for one launch, in name order, each resolved over its layers (the
    saved preset, `[defaults.child.NAME]`, the preset's `child.NAME`) and checked.
    `defaults` and `preset` are the nested tables (`nested`); `typed` the names `--child`
    turns on; `left_out` the launch's `--leave-out` names, of which `child.NAME` takes one
    out. A child that reports to its caller and is named only in `defaults` is not on:
    no launch here has a caller, and that table is the layer `launch_child` reads over
    the saved preset. `has_parent_name` is None when checking presets without resolving a
    launch. Raises `ChildRefused`."""
    defaults = dict(defaults or {})
    preset = dict(preset or {})
    dropped = {n[len(LEAVE_OUT_PREFIX):] for n in left_out if n.startswith(LEAVE_OUT_PREFIX)}
    for name in typed:
        if not isinstance(name, str) or not _PRESET_NAME.fullmatch(name):
            raise ChildRefused("unknown-child", str(name), f"{name!r} is not a child "
                               "preset's name", "moxi launcher presets list shows them")
    names = sorted(({*defaults, *preset, *typed}) - dropped)
    out: list[Child] = []
    for name in names:
        saved = cat.resolved(name)
        values = merge(merge(saved.values, defaults.get(name, {})), preset.get(name, {}))
        if name not in preset and name not in typed and reports_to_caller(values):
            continue
        child = check_child(name, values, harness, available=available,
                            conditions=conditions, parent=parent,
                            has_parent_name=has_parent_name,
                            origin=saved.origin, briefs=briefs)
        out.append(with_own_children(
            cat, child, nested(values), harness=harness, available=available,
            conditions=conditions,
            has_parent_name=has_parent_name, briefs=briefs) if nested(values) else child)
    _refuse_one_name(out)
    return out


def _refuse_one_name(out: Sequence[Child]) -> None:
    seen: dict[str, str] = {}
    for child in out:
        if child.name in seen:
            raise ChildRefused("child-key", child.preset, f"child.{child.preset} and "
                               f"child.{seen[child.name]} both run as {child.name!r}",
                               "give one of them another name")
        seen[child.name] = child.preset


def with_own_children(cat: Catalogue, child: Child,
                       tables: Mapping[str, Mapping[str, object]], *, harness: str,
                       available: Callable[[str], bool],
                       conditions: Callable[[str], bool],
                       has_parent_name: bool | None,
                       briefs: Callable[[str], bool] | None) -> Child:
    """`child` with the children its own preset turns on (`tables`, its nested `child`
    tables) resolved, checked as children of a session on the child's harness (its
    `harness` row, else the launch's `harness`), and
    recorded under its `children`. A child's name comes from its parent launch's
    (`api`'s child fork name), so `has_parent_name` is the parent launch's. Raises
    `ChildRefused`, `child-key` for one that names children of its own."""
    harness = str(dict(child.settings.get("rows") or {}).get("harness") or harness)
    kids: list[Child] = []
    for name in sorted(tables):
        saved = cat.resolved(name)
        values = merge(saved.values, tables[name])
        if nested(values):
            raise ChildRefused("child-key", name, f"child.{name} names children of its "
                               f"own, and it is a child of child.{child.preset}; "
                               "children go two levels deep at most",
                               f"drop the child tables under child.{name}")
        kids.append(check_child(name, values, harness, available=available,
                                conditions=conditions, parent=True,
                                has_parent_name=has_parent_name,
                                origin=saved.origin, briefs=briefs))
    _refuse_one_name(kids)
    return Child(child.preset, MappingProxyType(
        {**child.settings, "children": [kid.as_json() for kid in kids]}), child.origin)


def show(cat: Catalogue, name: str) -> dict[str, object]:
    """`moxi launcher presets show child.NAME`: the preset resolved (its `from` taken in),
    every key at its value, with where it came from, and `unused`: the keys its start
    leaves unused (`FORK_UNUSED` for a fork, none for a fresh child)."""
    saved = cat.resolved(name)
    settings: dict[str, object] = {k: _copy(s.default) for k, s in KEYS.items()}
    settings.pop("from", None)
    report = {k: _copy(s.default) for k, s in REPORT_KEYS.items()}
    for key, value in saved.values.items():
        if key == "report" and isinstance(value, Mapping):
            report.update(value)
        else:
            settings[key] = _plain(value)
    settings["report"] = report
    unused = sorted(FORK_UNUSED) if settings["start"] == "fork" else []
    return {"name": name, "origin": saved.origin, "values": settings, "unused": unused}


def customization(cat: Catalogue, name: str) -> dict[str, object]:
    """Valid seeds for customizing one shipped child.

    `copy` links a root preset through `from`; an already-derived preset becomes a
    self-contained sparse snapshot because a second inheritance level is refused.
    `edit` always uses that same sparse snapshot without `from`, so saving it under the
    shipped name shadows the shipped table without starting from itself. Neither seed
    fills implicit `KeySpec` defaults."""
    own = cat.saved(name)
    resolved = _plain(cat.resolved(name).values)
    snapshot = {key: value for key, value in resolved.items() if key != "from"}
    copy = {"from": name} if own.values.get("from") in (None, "") else snapshot
    return {"copy": copy, "edit": snapshot}


__all__ = [
    # keep-sorted start
    "ASK_HEADING",
    "BRIEFS_GROUP",
    "BRIEF_BOUND_S",
    "BUILT",
    "Brief",
    "BriefFacts",
    "Catalogue",
    "Child",
    "ChildRefused",
    "DECLINED",
    "FIRE_HEADING",
    "FORK_CACHE_MEASURED",
    "FORK_REFUSED_APIS",
    "FORK_ROWS",
    "FORK_UNUSED",
    "GROUP",
    "KEYS",
    "KeySpec",
    "LATER_NOTHING",
    "LAUNCH_FAILED",
    "LEAVE_OUT_PREFIX",
    "NAME_FORM",
    "NOT_YET",
    "NO_CHILDREN",
    "REPORT_KEYS",
    "ROW_FORMS",
    "SLOT",
    "STATUS",
    "STATUS_LABEL",
    "STATUS_PARENT_TOOLS",
    "STATUS_TAGS",
    "Saved",
    "TABLE",
    "TABLES",
    "USER",
    "brief_bound_s",
    "build_brief",
    "builders",
    "can_steer",
    "check_child",
    "check_child_problems",
    "customization",
    "later_text",
    "merge",
    "needs",
    "nested",
    "quotes_fire_text",
    "registered",
    "reminder_calls",
    "report_life_s",
    "reports_to_caller",
    "resolve_on",
    "runs_children",
    "session_name",
    "shipped",
    "show",
    "target_here",
    "tool_rows",
    "warnings",
    "with_fire_text",
    "with_own_children",
    # keep-sorted end
]
