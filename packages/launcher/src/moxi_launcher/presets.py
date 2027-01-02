"""Seats and project presets: the user's `presets.toml`, checked, and one launch's values
resolved over the flag catalog.

The file is `CONFIG/presets.toml` (`moxi.paths.Layout("launcher").config_dir()`), read in
place by `moxi.config` and edited by the user. Moxi ships no presets. Its `[defaults]` is
also written one key at a time, keeping every other byte, by `moxi config set launcher
defaults.<row>` and `unset`, which the Settings page runs: the table hook in `defaults.py`
checks each change by the rules here. A seat or project preset is written whole by
`save` and taken out by `remove`, which `moxi launcher presets set` and `remove` and the
page's `/api/preset` and `/api/preset-remove` run, each keeping every other byte. Nothing
else writes the file.

    [defaults]                 # the user's per-row defaults; posture rows live here
    permission_mode = "bypassPermissions"

    [seat.planner]             # a seat: who
    harness = "claude"
    identity = "planner"       # comms name; ignored with a warning when comms is absent
    home = "moxi"              # a path, or a project key when projects is installed
    instructions_file = "~/agents/planner.md"

    [project.moxi]             # a project preset: where
    project = "moxi"           # or cwd = "/path"
    harness = "codex"

Every key of a seat or project preset is a row of the preset's harness or a launcher row
(`moxi launcher catalog` lists them); a seat may also name its `home`. A `[defaults]` key
is a launcher row or a row of any harness, and applies to launches of the harnesses that
have it; `takes_policy_directors` is refused there by name (`PER_SEAT`), since it is
one seat's choice. A seat's standing text is `instructions` or `instructions_file`, never
both. A preset names at most one place: `cwd`, `project`, `scratch`, `inbox` or (a
seat's) `home`. A `home` holding `/` or `\\`, or starting with `~` or `.`, is a path; any
other is a project key. `inbox` is a new notes inbox one-off's slug: the launch starts in
notes' folder for it, made at launch.

`steered_by`, who may steer a session in the middle of its turn, and `comms_tools`, which
gives it comms' message tools even where its shell can send, may stand in `[defaults]` as
in a preset. comms' wrapper takes `director`, `scope`, `steered_by` and `comms_tools` only
for a launch with an identity: one without that chose any of them is warned that it is
ignored.

Resolving one launch. Each row's value is, each later one winning: the catalog's shipped
default; `[defaults]`; the one preset named, if any; the flags typed. A launch names at
most one preset, a seat or a project preset, and never draws values from a second. Where
the session starts is taken whole from the latest of those that names a place. A row the
launch leaves out (`--leave-out`) is taken out of `[defaults]` and the preset first, so it
holds its shipped default whatever they set. A posture row whose value, from the preset,
typed or left out, differs from its effective default (the `[defaults]` value, else the
shipped one) needs `--off-posture`, else the launch is refused naming both values.

Projects, when installed, are read only here and only when a launch or a check asks:
`get(key)` for a project key, `for_path(dir)` for a directory's key, `Project.agents` for
the project listing. Never from a listener.
"""

from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import MappingProxyType

from moxi import exit as codes
from moxi import files, modules, place
from moxi import harnesses as harness_table
from moxi.config import ConfigError, Schema
from moxi.config import load as load_config
from moxi.paths import Layout

# keep-sorted start
from . import accounts
from . import catalog
from . import children
from . import named_terminal
from . import skills
from . import slots
from . import start_text
from .catalog import BadValue
from .catalog import NeedsModule
from .catalog import Owned
from .catalog import Refused
# keep-sorted end

MODULE = "launcher"
FILE = "presets.toml"
#: The preset kinds, as the file's tables and the launch log name them.
KINDS = ("seat", "project")
#: The seat key that is not a catalog row: where the seat starts, a path or a project key.
HOME = "home"
#: The key of a seat or project preset that is no catalog row and no launch setting: whether
#: the lists of agents and setups show it (`Presets.is_listed`), true or false.
LISTED = "listed"
#: The row of config overrides, `key=value` each; one keyed as a posture row is refused.
CONFIG = "config"
#: The texts a launch takes inline or from a file: the pairs of rows that spell each.
TWO_SPELLINGS = (("brief", "brief_file"), ("instructions", "instructions_file"))
#: The rows (and the seat's `home`) that name where a session starts; a layer names one.
PLACE = ("cwd", "project", "scratch", "inbox", HOME)
#: The catalog rows of `PLACE`: every place but a seat's `home`.
PLACE_ROWS = tuple(key for key in PLACE if key != HOME)
#: The launcher's share of Codex's start context, in characters. A Codex seat whose
#: identity block and instructions pass it is warned about at check, where its
#: instructions travel in the start context (`_codex_instructions_hosted` false). turns
#: gives the
#: modules that answer at a Codex session's start 9000 characters between them, an even
#: share each, and comms answers there too, so the launcher counts on half.
CODEX_START_CEILING = 4500
#: turns' Codex host, which a Codex launch with turns runs under.
CODEX_HOST = "moxi-turns-codex-host"
#: turns' OpenCode host, which an OpenCode launch with turns runs under.
OPENCODE_HOST = "moxi-turns-opencode-host"
#: turns' shared ACP host.
ACP_HOST = "moxi-turns-acp-host"
#: The comms interface whose names the launcher calls: `identity_state`, and the Codex
#: wrapper `moxi comms codex` that ships with it. An older comms offers neither.
COMMS_INTERFACE = 2
#: The rows `[defaults]` refuses, each with why: one line there would set every launch.
#: Opting out of comms' policy directors is one seat's choice; as a default it would
#: undo the policy for every seat.
PER_SEAT = MappingProxyType({
    catalog.TAKES_POLICY: "one line in [defaults] would opt every seat out of comms' "
                          "policy directors",
    skills.WRITING_ROW: "writing in your name is approved one agent at a time",
})
#: The start postures every install takes; `with:<identity>` needs comms.
POSTURES = ("operator", "go")
WITH = "with:"

SHIPPED, DEFAULTS, PRESET, TYPED = "shipped", "defaults", "preset", "typed"
#: How `--leave-out` names a child preset to take out (`moxi_launcher.children`).
CHILD_PREFIX = "child."
#: The source of a row filled by the launcher itself (a project preset's name sequence).
FILLED = "filled"
#: The source of a row the launch leaves out: it holds its shipped default.
LEFT_OUT = "left-out"
#: The values key that marks an ACP launch's mode row as the person's saved `[defaults]`
#: mode where nothing asks, taken because a person started the launch
#: (`Resolved.mode_from_defaults`). A replay asks again whether a person makes it.
MODE_FROM_DEFAULTS = "mode_from_defaults"

_SCHEMA_TEXT = """
[defaults]
type = "table"
default = {}
doc = "The user's per-row defaults, under every preset; posture rows live here."
read = "use"

[seat]
type = "table"
default = {}
doc = "The seats, one table each: who a session is."
read = "use"

[project]
type = "table"
default = {}
doc = "The project presets, one table each: where a session works."
read = "use"

[child]
type = "table"
default = {}
doc = "The child presets, one table each: a session another session launches."
read = "use"

[rotation]
type = "table"
default = {}
doc = "The run queue's rotation entries, one table each: a harness that takes queued work, and on what terms."
read = "use"
"""

_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_schema: Schema | None = None


# -- refusals -------------------------------------------------------------------------

class UnknownPreset(Refused):
    """A launch names a preset the file does not hold."""

    code = "no-preset"

    def __init__(self, kind: str, name: str):
        self.kind, self.name = kind, name
        what = "seat" if kind == "seat" else "project preset"
        super().__init__(None, f"no {what} is named {name!r}",
                         "moxi launcher presets list shows them")


class BadPreset(Refused):
    """The preset a launch names, or the `[defaults]` under it, fails its check. Carries
    the first problem; exits as that problem does."""

    code = "bad-preset"

    def __init__(self, problem: "Problem"):
        self.found = problem
        if problem.code == "passed-prompt":
            self.code = problem.code
        self.exit_code = problem.exit_code
        super().__init__(problem.key, f"{problem.where}: {problem.problem}", problem.hint)


class OffPosture(Refused):
    """A posture row set off its effective default without `--off-posture`. `why` says,
    for a mode in which the harness asks nobody, why the prompts-off grant doesn't let it
    run (`prompts_off_refusal`). `taken` is given for an ACP launch's mode row that takes
    fewer values there (`compose.acp.ACP_MODE_VALUES`): the values it does take, which the
    hint then goes by, naming no `[defaults]`."""

    code = "off-posture"

    def __init__(self, row: str, value: object, default: object, source: str, *,
                 why: str | None = None, taken: tuple[str, ...] | None = None):
        self.value, self.default, self.source, self.why = value, default, source, why
        self.taken = taken
        whose = {TYPED: "typed", LEFT_OUT: "left out"}.get(source, "the preset's")
        off = "your default" if taken is None else "the default over ACP,"
        said = f"{row} {_show(value)} ({whose}) is off {off} {_show(default)}"
        if why:
            said += f", and it can't run with prompts off: {why}"
        hint = "launch with --off-posture to allow it"
        if taken is None:
            hint += ", or set it in [defaults]"
        elif value not in taken:
            hint = f"over ACP {row} takes {', '.join(taken)}: choose one of these"
        super().__init__(row, said, hint)


class OffPostureFile(Refused):
    """An ACP launch whose harness would take another permission posture from a file it
    reads, without `--off-posture`."""

    code = "off-posture"


class GuardMissed(Refused):
    """An ACP launch where a setting of the person's lets calls that a guard covers run
    without asking, so the guard would not judge them. `--off-posture` does not lift it."""

    code = "guard-missed"


class OffSettings(OffPosture):
    """A `settings` row holding a key the launcher cannot judge, or that could not be
    read, without `--off-posture`."""

    def __init__(self, settings: catalog.Settings, source: str):
        self.value, self.default, self.source = settings.value, "", source
        whose = {TYPED: "typed", DEFAULTS: "from [defaults]"}.get(source, "the preset's")
        key = settings.unjudged[0]
        unread = key == catalog.COULDNT_BE_READ
        why = settings.problem if unread else f"{key} is a key Moxi does not know"
        Refused.__init__(self, "settings", f"settings {_show(settings.value)} ({whose}): "
                                           f"{why}",
                         catalog.unread_hint(settings.value) if unread else
                         "launch with --off-posture to allow it, or leave it out")


class NotYet(Refused):
    """A launch shape the links it needs do not take yet."""

    code = "not-yet"


class LaunchRule(Refused):
    """An ACP launch its harness's turns profile refuses, with the profile's reason."""

    code = "launch-rule"


class ScratchNotes(Refused):
    """A scratch launch given a notes folder: by its `notes_dir` value, or by a folder
    notes would keep notes for. A scratch launch keeps nothing."""

    code = "scratch-notes"


class PostureBrief(Refused):
    """A brief that doesn't fit the start posture: a `go` launch with nothing to start on,
    or a brief under `with:<identity>`, whose director sends the first message."""

    code = "posture-brief"


class NeedsProjects(Refused):
    """A project key with projects not installed."""

    code = "needs-module"

    def __init__(self, what: str):
        super().__init__("project", f"{what} names a project key, which needs projects",
                         "install moxi-projects, or give a path")


class UnknownProject(Refused):
    """projects has no project by this key."""

    code = "no-project"

    def __init__(self, key: str, fix: str | None):
        self.key = key
        super().__init__("project", f"no project is named {key!r}",
                         fix or "moxi projects list shows them")


class ProjectsUnreadable(Refused):
    """projects' store could not be read, or was written by a newer projects."""

    code = "projects-unreadable"

    def __init__(self, reason: str, fix: str | None):
        super().__init__("project", f"projects can't be read: {reason}",
                         fix or "moxi doctor shows what is wrong")


class ProjectsBusy(ProjectsUnreadable):
    """projects' store stayed locked past its wait."""

    code = "busy"
    exit_code = codes.TEMPFAIL


# -- the file -------------------------------------------------------------------------

@dataclass(frozen=True)
class Preset:
    """One seat or project preset, as the file writes it."""

    kind: str
    name: str
    values: Mapping[str, object]
    #: Its nested child tables (`[<kind>.<name>.child.NAME]`), name to keys: the children
    #: it turns on (`moxi_launcher.children`). They are no rows, so `values` leaves them
    #: out.
    children: Mapping[str, Mapping[str, object]] = field(default_factory=dict)

    @property
    def where(self) -> str:
        return f"{self.kind}.{self.name}"

    @property
    def harness(self) -> object:
        """The harness the preset names, or None."""
        return self.values.get("harness")


@dataclass(frozen=True)
class Presets:
    """The presets file at one reading. A file that does not exist reads empty."""

    path: Path
    defaults: Mapping[str, object]
    seats: Mapping[str, Preset]
    projects: Mapping[str, Preset]
    #: The user's child presets (`[child.NAME]`), name to keys.
    children: Mapping[str, Mapping[str, object]] = field(default_factory=dict)
    #: `[defaults.child.NAME]`, name to keys: children on for every launch, save one that
    #: reports to its caller, for which it is the layer `launch_child` reads.
    default_children: Mapping[str, Mapping[str, object]] = field(default_factory=dict)
    #: The run queue's rotation entries, `name: values`, in the file's order; checked by
    #: `rotation`, not here.
    rotation: Mapping[str, Mapping[str, object]] = MappingProxyType({})

    def table(self, kind: str) -> Mapping[str, Preset]:
        if kind not in KINDS:
            raise ValueError(f"no preset kind {kind!r}; the kinds are {', '.join(KINDS)}")
        return self.seats if kind == "seat" else self.projects

    def get(self, kind: str, name: str) -> Preset:
        """The preset `name` of `kind`, or `UnknownPreset`."""
        found = self.table(kind).get(name)
        if found is None:
            raise UnknownPreset(kind, name)
        return found

    def all(self) -> list[Preset]:
        """Every preset: the seats, then the project presets, each by name."""
        return [*(self.seats[n] for n in sorted(self.seats)),
                *(self.projects[n] for n in sorted(self.projects))]

    def is_listed(self, kind: str, name: str) -> bool:
        """Whether the lists of agents and setups show the preset `name` of `kind`: its own
        `listed` when that is true or false, else whether no rotation entry of the file
        names it as its `preset` (`seat.NAME` or `project.NAME`), in rotation or not. A
        preset the file lacks is answered by the entries alone."""
        preset = self.table(kind).get(name)
        own = None if preset is None else preset.values.get(LISTED)
        if isinstance(own, bool):
            return own
        where = f"{kind}.{name}"
        return not any(values.get("preset") == where for values in self.rotation.values())


def schema() -> Schema:
    """The schema `moxi.config` reads the file with: three tables, whose contents this
    module checks against the catalog."""
    global _schema
    if _schema is None:
        _schema = Schema.parse(_SCHEMA_TEXT, source=f"{__package__} presets schema")
    return _schema


#: One requirement line of a distribution's metadata: the name, its version bounds (bare
#: or in parentheses), and the marker after `;`.
_REQUIREMENT = re.compile(r"\s*(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)\s*(\[[^\]]*\])?\s*"
                          r"\(?(?P<specs>[^;()]*)\)?\s*(;(?P<marker>.*))?$")


def needed(extra: str) -> str:
    """What to install for one of the launcher's extras, as a line names it: the
    distribution with the version bounds the launcher's own requirement for that extra
    gives, lower bound first (`moxi-comms>=0.3,<0.4` for `comms`). Read from the installed
    metadata, so no second copy of the version can fall behind; `moxi-<extra>` alone when
    the metadata can't be read."""
    from importlib import metadata

    fallback = f"moxi-{extra}"
    try:
        lines = metadata.requires("moxi-launcher") or []
    except metadata.PackageNotFoundError:
        return fallback
    wanted = re.compile(r"""\bextra\s*==\s*["']""" + re.escape(extra) + r"""["']""")
    for line in lines:
        found = _REQUIREMENT.match(line)
        if found is None or not wanted.search(found["marker"] or ""):
            continue
        specs = [s.strip() for s in found["specs"].split(",") if s.strip()]
        specs.sort(key=lambda s: not s.startswith(">"))
        return found["name"] + ",".join(specs)
    return fallback


def path(env: Mapping[str, str] | None = None) -> Path:
    """Where the user's presets live: `CONFIG/presets.toml`."""
    return Layout(MODULE).config_dir(env) / FILE


def read(file: str | os.PathLike | None = None, *,
         env: Mapping[str, str] | None = None) -> Presets:
    """Read the presets file (`file`, else `path(env)`) in place. Raises
    `moxi.config.ConfigError` naming the file when it is not TOML, holds a table other
    than `[defaults]`, `[seat.*]`, `[project.*]`, `[child.*]` and `[rotation.*]`, or a
    preset, child preset or rotation entry that is not a table."""
    from . import children
    where = Path(file) if file is not None else path(env)
    settings = load_config(MODULE, schema(), env=env, path=where)
    tables = {}
    for kind in KINDS:
        out = {}
        for name, values in settings[kind].items():
            if not isinstance(values, dict):
                raise ConfigError(where, f"{kind}.{name}", "is a value, not a preset's "
                                  "table", f"write it as [{kind}.{name}] with its keys "
                                  "under it")
            own = {k: v for k, v in values.items() if k != children.TABLE}
            out[name] = Preset(kind, name, MappingProxyType(own),
                               MappingProxyType(_child_tables(where, f"{kind}.{name}",
                                                              values)))
        tables[kind] = MappingProxyType(out)
    defaults = dict(settings["defaults"])
    nested = _child_tables(where, "defaults", defaults)
    defaults.pop(children.TABLE, None)
    saved = {}
    for name, values in settings[children.TABLE].items():
        if not isinstance(values, dict):
            raise ConfigError(where, f"child.{name}", "is a value, not a child preset's "
                              "table", f"write it as [child.{name}] with its keys under it")
        saved[name] = MappingProxyType(dict(values))
    rotation = {}
    for name, values in settings["rotation"].items():
        if not isinstance(values, dict):
            raise ConfigError(where, f"rotation.{name}", "is a value, not a rotation "
                              "entry's table", f"write it as [rotation.{name}] with its "
                              "keys under it")
        rotation[name] = MappingProxyType(dict(values))
    return Presets(
        where, MappingProxyType(defaults), tables["seat"], tables["project"],
        children=MappingProxyType(saved), default_children=MappingProxyType(nested),
        rotation=MappingProxyType(rotation))


def _child_tables(where: Path, at: str, values: Mapping[str, object]
                  ) -> dict[str, Mapping[str, object]]:
    """A table's nested `child` tables, name to keys. Raises `ConfigError` for a `child`
    key that is not a table of tables."""
    from . import children

    held = values.get(children.TABLE)
    if held is None:
        return {}
    if not isinstance(held, dict) or not all(isinstance(v, dict) for v in held.values()):
        raise ConfigError(where, f"{at}.child", "is not a table of child tables",
                          f"write each as [{at}.child.NAME]")
    return {name: MappingProxyType(dict(v)) for name, v in held.items()}


# -- checking -------------------------------------------------------------------------

ERROR, WARNING = "error", "warning"


@dataclass(frozen=True)
class Problem:
    """One thing wrong with a preset. `where` is `defaults`, `seat.<name>` or
    `project.<name>`; `key` the key at fault, if one is; `child` the child preset
    at fault, if one is; `level` `error` or `warning`."""

    where: str
    key: str | None
    problem: str
    hint: str
    code: str = "bad-value"
    level: str = ERROR
    exit_code: int = codes.USAGE
    child: str | None = None

    @classmethod
    def of(cls, where: str, key: str | None, exc: Refused, level: str = ERROR
           ) -> "Problem":
        return cls(where, key, exc.problem, exc.hint, exc.code, level, exc.exit_code)

    def as_json(self) -> dict:
        out = {"where": self.where, "key": self.key, "problem": self.problem,
               "hint": self.hint, "code": self.code, "level": self.level}
        if self.child is not None:
            out["child"] = self.child
        return out

    def __str__(self) -> str:
        key = f" {self.key}:" if self.key else ""
        return f"{self.level}: {self.where}:{key} {self.problem}; {self.hint}"


def check(file: str | os.PathLike | None = None, *, env: Mapping[str, str] | None = None,
          available: Callable[[str], bool] | None = None,
          presets: Presets | None = None) -> list[Problem]:
    """`moxi launcher presets check`: every preset and `[defaults]`, checked. Errors and
    warnings, in file order; none means the file is good. Types and values come from the
    catalog; a row whose module is absent fails with "needs <module>"; a project key must
    be known to projects; an `instructions_file` must be readable; an `agent` role must be
    found among the harness's role files; a preset that sets `recycle_at_limit =
    relaunch` must not launch in a scratch folder. A `[defaults]` relaunch is not
    flagged on a scratch launch: that launch holds `off` in its place, as `resolve` does.
    `[defaults]` is checked as `defaults_problems` checks it, so what a launch with no
    preset meets from it is warned of there. A `moxi.config.ConfigError` (the file is not
    TOML, or holds a table it should not) is raised, not returned."""
    avail = _avail(available)
    found = presets if presets is not None else read(file, env=env)
    return _all_problems(found, env, avail, per_where=False)


def _all_problems(found: Presets, env: Mapping[str, str] | None, avail, *,
                  per_where: bool) -> list[Problem]:
    """Every problem of a read presets file, as `check` reports it; with
    `per_where`, a child refusal is kept under every context that meets it instead
    of only the first, which is the set a write compares before and after."""
    defaults, problems = _check_defaults(found.defaults, avail)
    left_out = frozenset(p.key for p in problems if p.code == RETIRED)
    problems += _bare_launch(defaults, avail, env=env)
    # An empty harness is unset, as `resolve` reads it: the shipped default.
    base_harness = defaults.get("harness") or catalog.launcher()["harness"].default
    for preset in found.all():
        problems += _preset_problems(preset, defaults, base_harness, avail, env,
                                     left_out=left_out)
    return problems + _child_problems(found, base_harness, avail, per_where=per_where,
                                      env=env)


def _child_problems(found: Presets, base_harness: str, avail, *,
                    per_where: bool = False,
                    env: Mapping[str, str] | None = None) -> list[Problem]:
    """The file's child definitions and attachments checked in their launch contexts.

    A definition attached under defaults is checked for the defaults harness and every
    preset harness. A definition attached to one preset is checked for that preset's
    harness. Those contexts also reach a definition named by one level of `from`; an
    unattached definition is checked for the defaults harness. Each effective attachment
    is then resolved with defaults below the preset, exactly as a launch resolves it.
    An attachment may not contain `from`, including one written by hand. A child's own
    children (`[child.A.child.B]`) are checked with it, as the launch that turns it on
    checks them. A definition
    that reports to its caller, and its `[defaults]` attachment, are checked as
    `launch_child` checks them; that attachment turns it on for no preset. The children
    each context turns on are warned of when their `parent_instructions` together pass
    the start total of its harness in `env`, or take more than half of it
    (`children.start_warnings`), or, once, when turns is too old to keep them whole. In
    per-where form a refusal is kept once per where, child, code and problem, however
    many harness contexts reach the definition that holds it."""
    from . import children

    if not (found.children or found.default_children
            or any(p.children for p in found.all())):
        return []
    cat = children.Catalogue.of(found.children)
    out: list[Problem] = []
    seen: set[tuple[str, ...]] = set()

    def add(where: str, exc: children.ChildRefused) -> None:
        if per_where:
            mark = (where, exc.child, exc.code, exc.problem)
            if mark in seen:
                return
            seen.add(mark)
            out.append(Problem(where, None, exc.problem, exc.hint, code=exc.code,
                               child=exc.child))
            return
        mark = (exc.child, exc.code, exc.problem)
        if mark not in seen:
            seen.add(mark)
            out.append(Problem(where, None, exc.problem, exc.hint, code=exc.code,
                               child=exc.child))

    def warn(where: str, child: children.Child) -> None:
        for problem in children.warnings(child):
            mark = (where, child.preset, "child-warning", problem) if per_where else (
                child.preset, "child-warning", problem)
            if mark in seen:
                continue
            seen.add(mark)
            out.append(Problem(where, None, problem, children.warning_hint(problem),
                               code="child-warning", level=WARNING, child=child.preset))

    plans: dict[tuple[str, int], tuple[str, ...]] = {}

    def seat_warn(where: str, harness: str, kids: list) -> None:
        kept = len(children.parent_instructions(kid.settings for kid in kids))
        if not kept:
            return
        if (harness, kept) not in plans:
            plans[harness, kept] = children.seat_start(harness, kids, env=env)[1]
        for problem in plans[harness, kept]:
            mark = (where, "child-warning", problem)
            if problem == children.TURNS_TOO_OLD:
                mark = ("child-warning", problem)
            if mark in seen:
                continue
            seen.add(mark)
            out.append(Problem(where, None, problem, children.warning_hint(problem),
                               code="child-warning", level=WARNING))

    def collect(where: str, name: str, values, harness: str, origin: str, *,
                caller: bool = False):
        """Every problem of one resolved child in one context, added under `where`;
        the `Child` when it has none. `check_child` runs first, so a refusal it
        raises is kept beside the rest `check_child_problems` finds. The children its
        own preset turns on are then checked as a launch checks them
        (`with_own_children`). `caller` checks it as `launch_child` does."""
        conditions = lambda condition, h=harness: (  # noqa: E731 -- bound harness
            catalog.CONDITIONS[condition](h) is None)
        try:
            child = children.check_child(name, values, harness, available=avail,
                                         conditions=conditions, origin=origin,
                                         caller=caller)
            own = children.nested(values)
            if not own:
                warn(where, child)
                return child
            resolved = children.with_own_children(
                cat, child, own, harness=harness, available=avail,
                conditions=conditions, has_parent_name=None, briefs=None)
            warn(where, resolved)
            return resolved
        except children.ChildRefused as exc:
            add(where, exc)
            skipped_first = False
            for extra in children.check_child_problems(
                    name, values, harness, available=avail, conditions=conditions,
                    origin=origin, caller=caller):
                if not skipped_first and (extra.child, extra.code, extra.problem) == \
                        (exc.child, exc.code, exc.problem):
                    skipped_first = True
                    continue
                add(where, extra)
            return None

    contexts: dict[str, set[str]] = {name: set() for name in found.children}
    preset_contexts = [
        (p.where, dict(p.children), str(p.values.get("harness") or base_harness))
        for p in found.all()
    ]
    for name in found.default_children:
        contexts.setdefault(name, set()).update(
            {base_harness, *(harness for _, _, harness in preset_contexts)})
    for _, attached, harness in preset_contexts:
        for name in attached:
            contexts.setdefault(name, set()).add(harness)
    for name, harnesses in list(contexts.items()):
        try:
            base = cat.saved(name).values.get("from")
        except children.ChildRefused as exc:
            add(f"child.{name}", exc)
            continue
        if isinstance(base, str) and base:
            contexts.setdefault(base, set()).update(harnesses)

    for name in found.children:
        for harness in sorted(contexts.get(name) or {base_harness}):
            try:
                saved = cat.resolved(name)
            except children.ChildRefused as exc:
                add(f"child.{name}", exc)
                try:
                    own = cat.saved(name)
                except children.ChildRefused as own_exc:
                    add(f"child.{name}", own_exc)
                    continue
                conditions = lambda condition, h=harness: (  # noqa: E731 -- bound harness
                    catalog.CONDITIONS[condition](h) is None)
                for own_exc in children.check_child_problems(
                        name, own.values, harness, available=avail,
                        conditions=conditions, origin=own.origin,
                        caller=children.reports_to_caller(own.values)):
                    add(f"child.{name}", own_exc)
                continue
            collect(f"child.{name}", name, saved.values, harness, saved.origin,
                    caller=children.reports_to_caller(saved.values))

    effective = [("defaults", {}, base_harness), *preset_contexts]
    for where, nested_preset, harness in effective:
        attached = {**found.default_children, **nested_preset}
        bad_from = {name for name, values in attached.items() if "from" in values}
        for name in sorted(bad_from):
            add(where, children.ChildRefused(
                "child-key", name,
                f"an attachment for child.{name} cannot set from",
                f"set from in [child.{name}], or remove it from the attachment"))
        passed = []
        for name in sorted(attached.keys() - bad_from):
            try:
                saved = cat.resolved(name)
            except children.ChildRefused as exc:
                add(where, exc)
                try:
                    own = cat.saved(name)
                except children.ChildRefused:
                    own_values: Mapping[str, object] = {}
                    origin = children.USER
                else:
                    own_values = own.values
                    origin = own.origin
                merged = children.merge(
                    children.merge(own_values,
                                   found.default_children.get(name, {})),
                    nested_preset.get(name, {}))
                conditions = lambda condition, h=harness: (  # noqa: E731 -- bound harness
                    catalog.CONDITIONS[condition](h) is None)
                for extra in children.check_child_problems(
                        name, merged, harness, available=avail,
                        conditions=conditions, origin=origin):
                    add(where, extra)
                continue
            values = children.merge(
                children.merge(saved.values, found.default_children.get(name, {})),
                nested_preset.get(name, {}))
            if name not in nested_preset and children.reports_to_caller(values):
                # On for no launch: the layer launch_child reads, checked as it checks.
                if where == "defaults":
                    collect(where, name, values, harness, saved.origin, caller=True)
                continue
            child = collect(where, name, values, harness, saved.origin)
            if child is not None:
                passed.append(child)
        run_as: dict[str, str] = {}
        for child in passed:
            if child.name in run_as:
                add(where, children.ChildRefused(
                    "child-key", child.preset,
                    f"child.{child.preset} and child.{run_as[child.name]} both run as "
                    f"{child.name!r}", "give one of them another name"))
            else:
                run_as[child.name] = child.preset
        seat_warn(where, harness, passed)
    return out


def check_preset(preset: Preset, *, defaults: Mapping[str, object] | None = None,
                 env: Mapping[str, str] | None = None,
                 available: Callable[[str], bool] | None = None) -> list[Problem]:
    """One preset checked as `check` checks each, over `defaults` (the file's
    `[defaults]` as read): its own problems, errors and warnings, in file order. A save
    checks the table it would write with this."""
    avail = _avail(available)
    checked, found = _check_defaults(defaults or {}, avail)
    left_out = frozenset(p.key for p in found if p.code == RETIRED)
    base_harness = checked.get("harness") or catalog.launcher()["harness"].default
    return _preset_problems(preset, checked, base_harness, avail, env, left_out=left_out)


def _preset_problems(preset: Preset, defaults: Mapping[str, object], base_harness: str,
                     avail, env, *, left_out: frozenset[str] = frozenset()) -> list[Problem]:
    """One preset's problems over `defaults` as checked: its keys, then, when none of
    them is an error, the rules between rows and the checks that read more than the
    file, each run whatever the other finds. `left_out` names the retired rows of
    `[defaults]` (`_value_rules`). A `REFUSED_UNCARRIED` row the preset leaves unset and
    takes from `[defaults]`, which its plain harness can't carry, is warned of here
    (`_inherited_uncarried`)."""
    values, problems = _check_preset(preset, base_harness, avail)
    if any(p.level == ERROR for p in problems):
        return problems
    return (problems + _inherited_uncarried(preset, values, defaults, base_harness)
            + _value_rules(preset, values, defaults, base_harness, avail,
                           left_out=left_out)
            + _check_deep(preset, values, defaults, base_harness, avail, env))


def _value_rules(preset: Preset, values: Mapping[str, object],
                 defaults: Mapping[str, object], base_harness: str,
                 avail, *, left_out: frozenset[str] = frozenset()) -> list[Problem]:
    """The rules between rows (`catalog.refuse_values`) over what a launch of the preset
    resolves to with nothing typed: the shipped defaults, `[defaults]`, then the preset,
    whose place, when it names one, replaces the one `[defaults]` names. As `resolve`
    holds them: a `[defaults]` relaunch holds `off` where a launch of the preset can't
    recycle itself (`_no_way_out`), a retired value or row from `[defaults]`, and a
    `warn_at` there that names no mark, is left out (`defaults` as checked holds none;
    `left_out` names the retired rows), so a `[defaults]` `recycle_at_limit = compact`
    the preset doesn't override holds `off`, source `left-out`, and a seat or Codex
    launch that sets no `warn_at` holds none, so a `stop_at` it sets is refused here as
    at its launch. A `[defaults]` `stop_at` the preset doesn't override is left out where
    a launch of it can't relaunch itself (`_no_way_out`), as `_settle_stop` leaves it
    out, before the rules see it. A `stop_at` the preset sets on a launch that can't
    relaunch itself is warned of (`_stop_way_out`). The rows are those offered on that
    launch's target: the preset's, else the one `[defaults]` names, else the shipped
    one. A preset that sets `recycle_at_limit` itself is not left out."""
    harness = preset.harness if preset.harness in catalog.HARNESSES else base_harness
    rows = catalog.offered(harness, avail, _bare_target(values, defaults))
    effective = {name: row.default for name, row in rows.items()}
    effective.update({k: v for k, v in defaults.items() if k in rows})
    if [k for k in PLACE if catalog.is_set(values.get(k))]:
        effective.update({k: rows[k].default for k in PLACE if k in rows})
    effective.update({k: v for k, v in values.items() if k in rows})
    recycle_source = (LEFT_OUT if RECYCLE_AT_LIMIT in left_out
                      and RECYCLE_AT_LIMIT not in values else None)
    if (RECYCLE_AT_LIMIT not in values and effective.get(RECYCLE_AT_LIMIT) == "relaunch"
            and _no_way_out(harness, effective, DEFAULTS, avail) is not None):
        effective[RECYCLE_AT_LIMIT], recycle_source = "off", LEFT_OUT
    if (WARN_AT in effective and WARN_AT not in values and WARN_AT not in defaults
            and _no_default_mark(harness, preset, scratch=bool(effective.get("scratch")),
                                 source=SHIPPED)):
        effective[WARN_AT] = ""
    if (STOP_AT not in values and catalog.is_set(effective.get(STOP_AT))
            and _no_way_out(harness, effective, recycle_source, avail) is not None):
        effective[STOP_AT] = ""
    try:
        catalog.refuse_values(harness, effective, chosen=values, available=avail)
    except Refused as exc:
        return [Problem.of(preset.where, exc.row, exc)]
    if STOP_AT in values and catalog.is_set(effective.get(STOP_AT)):
        return _stop_way_out(preset, harness, effective, recycle_source, avail)
    return []


#: A preset's `stop_at` on a launch `presets check` can show can't relaunch itself.
STOP_NO_WAY_OUT_PRESET = ("stop_at needs a launch that can relaunch itself, its one way "
                          "out, and a launch of this preset {problem}, so each such launch "
                          "refuses it")


def _stop_way_out(preset: Preset, harness: str, effective: Mapping[str, object],
                  recycle_source: str | None, avail) -> list[Problem]:
    """A warning for a `stop_at` the preset sets where a launch of it, with nothing
    typed, fails the self-relaunch test (`selfrecycle.missing`, armed) on an item the
    preset shows: `recycle_at_limit` not relaunch, a Codex launch, a target other than a
    slot, slots not running here, a scratch folder. The handoff folder needs the launch's
    folder, and is left to the launch. A warning, not an error: a launch may type what
    the preset lacks (`--target slot`)."""
    found = _no_way_out(harness, effective, recycle_source, avail)
    if found is None:
        return []
    return [Problem(preset.where, STOP_AT, STOP_NO_WAY_OUT_PRESET.format(
        problem=found.problem), found.hint, catalog.StopMark.code, WARNING)]


def _no_way_out(harness: str, effective: Mapping[str, object],
                recycle_source: str | None, avail):
    """The first item of the self-relaunch test (`selfrecycle.missing`, armed) that a
    launch of `effective`, with nothing typed, fails among those that need no launch
    folder; None when it fails none."""
    from . import selfrecycle

    target = effective.get("target")
    return selfrecycle.missing(
        harness=harness, target=str(target or ""), in_slot=target == "slot", cwd=None,
        values=effective, source=recycle_source,
        slots_here=lambda: avail(slots.MODULE) and catalog.slots_here(), unplaced=True)


def defaults_problems(table: Mapping[str, object], *,
                      env: Mapping[str, str] | None = None,
                      available: Callable[[str], bool] | None = None) -> list[Problem]:
    """What `[defaults]` (`table`) meets, each at `where = "defaults"`: each key's own
    check, as a launch reads the table (`layered`), then the rule between its place rows;
    then, as warnings, what a launch of each harness with no preset and nothing typed meets
    from the values that pass (`_bare_launch`)."""
    avail = _avail(available)
    values, problems = _check_defaults(table, avail)
    return problems + _bare_launch(values, avail, env=env)


def _bare_target(values: Mapping[str, object], defaults: Mapping[str, object]) -> object:
    """The target a launch with nothing typed runs on: the one `values` (a preset's)
    name, else the one `defaults` name, else the shipped one."""
    for layer in (values, defaults):
        if layer.get("target") is not None:
            return layer["target"]
    return catalog.launcher()["target"].default


def _article(word: str) -> str:
    """The indefinite article before `word`: "an" before a vowel, else "a"."""
    return "an" if word[:1].casefold() in ("a", "e", "i", "o", "u") else "a"


def _bare_launch(defaults: Mapping[str, object], avail, *,
                 env: Mapping[str, str] | None = None) -> list[Problem]:
    """Warnings at `defaults` of what a launch of each harness with no preset and nothing
    typed meets from `defaults` (checked values): a Muse-only config fence that leaves
    the default out, a `REFUSED_UNCARRIED` row a plain harness can't carry, which every
    launch of it is refused for, the rules between rows as `_value_rules` lays them, each keyed by
    the row its rule names. A `[defaults]` relaunch is one warning, and only where no
    launch on this machine can relaunch itself because slots does not run here
    (`RELAUNCH_NOWHERE`); where slots run, the row's own description says which launches
    leave it out. A harness that is not offered the key (its catalog's `links` leave the row
    out) meets nothing. One met on every harness offered the key says "a launch with no
    preset"; one met on some names the harness. A `REFUSED_UNCARRIED` row's line names
    every launch of the harness whose seat or project preset doesn't set the row, since
    those are refused too (each such preset is also warned of at its own table). The
    rows offered are those on the target `defaults` set, else the shipped one."""
    bare_target = _bare_target({}, defaults)
    met: dict[tuple, list[str]] = {}
    account_problems: dict[tuple[str, str], Problem] = {}
    for harness in catalog.HARNESSES:
        if refused := accounts.conflict(defaults, harness, env):
            account_problems.setdefault(
                refused,
                Problem("defaults", "account", refused[0], refused[1],
                        "account-conflict"))
        launch_defaults = defaults
        left_out = _contextual_default_problem(defaults, harness)
        if left_out is not None:
            met.setdefault((left_out.key, "left-out", left_out.problem, left_out.hint,
                            left_out.code), []).append(harness)
            launch_defaults = {key: value for key, value in defaults.items()
                               if key != left_out.key}
        uncarried = [problem for key in REFUSED_UNCARRIED
                     if (problem := _not_carried_problem(
                         "defaults", key, launch_defaults.get(key), harness)) is not None]
        if uncarried:
            found = uncarried[0]
            met.setdefault((found.key, "uncarried", found.problem, found.hint, found.code),
                           []).append(harness)
            continue
        bare = Preset("project", "", MappingProxyType({"harness": harness}))
        refused = _value_rules(bare, {}, launch_defaults, harness, avail)
        if refused:
            found = refused[0]
            met.setdefault((found.key, "refused", found.problem, found.hint, found.code),
                           []).append(harness)
            continue
    out = []
    for (key, outcome, problem, hint, code), harnesses in met.items():
        takers = [h for h in catalog.HARNESSES
                  if key in catalog.offered(h, avail, bare_target)]
        name = harness_table.display_name(harnesses[0])
        who = ("a launch with no preset" if len(harnesses) == len(takers)
               else f"{_article(name)} {name} launch with no preset")
        if outcome == "uncarried":
            words = (f"every {name} launch is refused unless its seat or project preset "
                     f"sets {key} = []: {problem}")
            hint = (f"take {key} out of [defaults], or set {key} = [] on each "
                    f"{harnesses[0]} seat or project preset with moxi launcher presets "
                    f"set KIND NAME {key}='[]' or in the file (the page can't set an "
                    f"empty list)")
        elif outcome == "refused":
            words = f"{who} is refused: {problem}"
        elif outcome == "left-out":
            words = f"{who} leaves {key} out: {problem}"
        else:
            words = f"recycle_at_limit relaunch does nothing on {who}: it {problem}"
        out.append(Problem("defaults", key, words, hint, code, WARNING))
    if (defaults.get(RECYCLE_AT_LIMIT) == "relaunch"
            and not (avail(slots.MODULE) and catalog.slots_here())
            and any(RECYCLE_AT_LIMIT in catalog.offered(harness, avail, bare_target)
                    for harness in catalog.HARNESSES)):
        out.append(Problem("defaults", RECYCLE_AT_LIMIT, RELAUNCH_NOWHERE,
                           RELAUNCH_NOWHERE_HINT, "relaunch-slots", WARNING))
    return [*account_problems.values(), *out]


def _check_defaults(table: Mapping[str, object], avail, *,
                    launching: bool = False) -> tuple[dict, list[Problem]]:
    """`[defaults]`: each key a launcher row or a row of some harness, its value checked
    against each such row; a row in `PER_SEAT` is refused by name (`per-seat`). A retired
    row or value (code `retired`), and a `warn_at` text that passes its row's check and
    names no mark (`catalog.refuse_warn_mark`, code `warn-mark`), is a warning, not an
    error: `[defaults]` serves every launch, so it is left out of each launch with a
    warning naming the fix (`layered`). `launching` is as in `_passed_on_problem`."""
    values: dict = {}
    problems: list[Problem] = []
    where = "defaults"
    for key, value in table.items():
        if key in PER_SEAT:
            problems.append(Problem(where, key, f"{key} can't be set in [defaults]: "
                                    f"{PER_SEAT[key]}", f"set {key} on each seat or "
                                    "project preset that opts out", "per-seat"))
            continue
        rows = ([catalog.launcher()[key]] if key in catalog.launcher() else
                [catalog.load(h)[key] for h in catalog.HARNESSES if key in catalog.load(h)])
        if not rows:
            problems.append(Problem(where, key, f"{key} is not a launcher row or a row of "
                                    "any harness", "moxi launcher catalog lists the rows",
                                    "unknown-key"))
            continue
        problem = None
        for row in rows:
            problem = _row_problem(where, key, row, value, avail)
            if problem is not None:
                break
            values[key] = _checked(row, value)
        if problem is None and key == WARN_AT and key in values:
            problem = _warn_mark_problem(where, values[key])
        if problem is None and key in values:
            # A default reaches every launch of each harness that takes the row; a
            # harness that passes nothing on leaves `extra_flags` out of its launches.
            # Muse's config fence is contextual: a clashing default is left out only
            # when the selected launch is Muse.
            harnesses = ([h for h in catalog.HARNESSES if catalog.passes_on(h)]
                         if key == catalog.EXTRA else
                         [h for h in catalog.HARNESSES if key in catalog.load(h)])
            if key == CONFIG:
                harnesses = [h for h in harnesses if h != "muse"]
            if key == catalog.EXTRA:
                refusing = [h for h in harnesses
                            if _passed_on_problem(where, key, values[key], (h,),
                                                  launching=launching) is not None]
                if refusing and len(refusing) < len(harnesses):
                    problems.append(Problem(
                        where, key,
                        f"a {', '.join(refusing)} launch would refuse this "
                        f"{key} value; every other launch takes it as judged "
                        "for its own harness",
                        "leave it here for the launches that take it, or set "
                        f"{key} = [] on each {refusing[0]} preset that must "
                        "not carry it", "passed-prompt", WARNING))
                elif refusing:
                    found = [_passed_on_problem(where, key, values[key], (h,),
                                                launching=launching)
                             for h in harnesses]
                    problem = next(
                        (one for one in found if one is not None
                         and one.code == "owned"),
                        next(one for one in found if one is not None))
            else:
                problem = _passed_on_problem(where, key, values[key],
                                             harnesses, launching=launching)
            if problem is None and not launching:
                problems += _judged_at_launch(where, key, values[key])
        if problem is not None:
            values.pop(key, None)
            if problem.code == RETIRED:
                problem = replace(problem, level=WARNING)
            problems.append(problem)
    problems += _check_place(where, values, allow_home=False)
    return values, problems


def _warn_mark_problem(where: str, value: object) -> Problem | None:
    """The warning of a `[defaults]` `warn_at` that names no mark
    (`catalog.refuse_warn_mark`), which each launch leaves out; None for a good one."""
    try:
        catalog.refuse_warn_mark({WARN_AT: value})
    except catalog.WarnMark as exc:
        return Problem.of(where, WARN_AT, exc, WARNING)
    return None


def _judged_at_launch(where: str, key: str, value: object) -> list[Problem]:
    """The warning of settings a check leaves to the launch: a file whose name is
    relative, or that is not there to read."""
    given = catalog.read_settings("claude", {key: value}, cwd=None) if key in (
        "settings", catalog.EXTRA) else None
    if given is None or given.judged:
        return []
    return [Problem(where, key, f"the settings file {given.value} is judged at the launch, "
                                "from the launch's own folder",
                    "nothing to do, or name the file by its whole path to have it "
                    "judged here", "judged-at-launch", WARNING)]


def _passed_on_problem(where: str, key: str, value: object, harnesses: Sequence[str], *,
                       launching: bool = False) -> Problem | None:
    """The refusal every launch of one of `harnesses` would meet at compose for `value`
    of `key`: flags passed on (`extra_flags`) that spell an owned or a posture row, or
    stand in for one, and config overrides (`config`) keyed as a posture row, with a
    key the harness holds (`catalog.HELD_KEYS`), or at a path a row, the posture or
    an owner sets in the config object (`catalog.refuse_config_keys`). `launching` is
    True for a launch's own reading of its layers, which leaves each word the launcher
    cannot judge, and the launch's settings, to the launch's checks: they know the
    launch's folder and whether it allows such words."""
    source = "[defaults]" if where == DEFAULTS else f"preset {where}"
    for harness in harnesses:
        try:
            if key == catalog.EXTRA:
                settings = (catalog.SETTINGS_AT_LAUNCH if launching else
                            catalog.read_settings(harness, {key: value}, cwd=None))
                catalog.refuse_passthrough(harness, value, source=source,
                                           off_posture=launching, settings=settings)
            elif key == CONFIG:
                catalog.refuse_held_keys(harness, value)
                catalog.refuse_posture_keys(harness, value)
                catalog.refuse_config_keys(harness, value)
            elif key == "settings" and not launching:
                settings = catalog.read_settings(harness, {key: value}, cwd=None)
                if settings is not None:
                    settings.refuse(harness, source=source,
                                    allow_off_posture=where != DEFAULTS)
        except (Owned, catalog.NoPassthrough, catalog.ConfigKey,
                catalog.PassedPrompt, catalog.UnjudgedFlag) as exc:
            return Problem.of(where, key, exc)
    return None


#: The launcher rows a plain harness can't carry that a preset of it is refused for at
#: check; the others it can't carry are refused when the launch composes.
REFUSED_UNCARRIED = ("skills",)


def _not_carried_problem(where: str, key: str, value: object,
                         harness: str) -> Problem | None:
    """The refusal every launch of a plain `harness` would meet at compose for a preset's
    `value` of a `REFUSED_UNCARRIED` row it can't carry (`compose.plain.NOT_CARRIED`)."""
    if key not in REFUSED_UNCARRIED or not catalog.is_set(value):
        return None
    if catalog.plain(harness):
        from .compose import plain

        try:
            plain.refuse_not_carried(harness, {key: value})
        except plain.NotCarried as exc:
            return Problem.of(where, key, exc)
        return None
    return None


def _inherited_uncarried(preset: Preset, values: Mapping[str, object],
                         defaults: Mapping[str, object], base_harness: str) -> list[Problem]:
    """Warnings at the preset for each `REFUSED_UNCARRIED` row it leaves unset whose
    `[defaults]` value its plain harness can't carry, so every launch of it that sets no
    value of its own is refused at compose. A preset that sets the row, `[]` included,
    meets nothing."""
    harness = preset.harness if preset.harness in catalog.HARNESSES else base_harness
    out = []
    for key in REFUSED_UNCARRIED:
        if key in values:
            continue
        found = _not_carried_problem(preset.where, key, defaults.get(key), harness)
        if found is not None:
            out.append(replace(
                found, level=WARNING,
                problem=f"a launch of this {preset.kind} preset that sets no {key} of its "
                        f"own is refused, as it takes {key} from [defaults]: "
                        f"{found.problem}",
                hint=f"set {key} = [] here with moxi launcher presets set "
                     f"{preset.kind} {preset.name} {key}='[]' or in the file (the page "
                     f"can't set an empty list), or take {key} out of [defaults]"))
    return out


def _contextual_default_problem(defaults: Mapping[str, object],
                                harness: str) -> Problem | None:
    """The Muse config fence met by this launch's `[defaults]` value, if any.

    Codex validates the shared `config` row in `_check_defaults`. Muse's prefix keys are
    its own, so they are checked only for a Muse launch and leave that default out.
    """
    if harness != "muse" or CONFIG not in defaults:
        return None
    return _passed_on_problem("defaults", CONFIG, defaults[CONFIG], (harness,))


def _check_preset(preset: Preset, base_harness: str, avail,
                  harness: str | None = None, *,
                  launching: bool = False,
                  target: object = None) -> tuple[dict, list[Problem]]:
    """One preset's keys against its harness's rows and the launcher's. `harness`, when
    given, is the harness the launch uses, which may differ from the preset's own;
    `target`, when given, the target it runs on. A row is checked as offered on that
    target, else on the one the preset sets, else on some launch target of the harness
    (`catalog.Row.untaken`): a launch on another is refused it when it is laid.
    `launching` is as in `_passed_on_problem`."""
    where = preset.where
    problems: list[Problem] = []
    if not _NAME.fullmatch(preset.name):
        problems.append(Problem(where, None, f"{preset.name!r} is not a preset name",
                                "name it with letters, digits, ., _ and -, starting with "
                                "a letter or digit", "bad-name"))
    if harness is None:
        harness = preset.harness if preset.harness is not None else base_harness
        if harness not in catalog.HARNESSES:
            problems.append(Problem(where, "harness", f"harness cannot be {harness!r}",
                                    "set it to one of "
                                    + ", ".join(map(repr, catalog.HARNESSES))))
            return {}, problems
    if target is None:
        target = preset.values.get("target")
    values: dict = {}
    for key, value in preset.values.items():
        if key == LISTED:
            # No launch takes it, so it stays out of the values a launch reads.
            if not isinstance(value, bool):
                problems.append(Problem(where, key, f"listed is {value!r}, not true or false",
                                        "set listed = true or listed = false, or leave it "
                                        "out"))
            continue
        if key == HOME and preset.kind == "seat":
            if not isinstance(value, str) or not value.strip():
                problems.append(Problem(where, key, "home is not a path or a project key",
                                        "set it to a path, or a project key"))
                continue
            values[key] = value
            continue
        row = catalog.row(harness, key)
        if row is None:
            extra = " or the seat's home" if preset.kind == "seat" else ""
            problems.append(Problem(where, key, f"{key} is not a {harness} row or a "
                                    "launcher row", f"moxi launcher catalog {harness} "
                                    f"lists them{extra}", "unknown-key"))
            continue
        problem = _row_problem(where, key, row, value, avail, harness, target)
        if problem is not None:
            problems.append(problem)
            continue
        values[key] = _checked(row, value)
        problem = (_not_carried_problem(where, key, values[key], harness)
                   or _passed_on_problem(where, key, values[key], (harness,),
                                         launching=launching))
        if problem is not None:
            problems.append(problem)
        elif not launching and harness in catalog.POSTURE_SETTINGS:
            problems += _judged_at_launch(where, key, values[key])
    for inline, from_file in TWO_SPELLINGS:
        if values.get(inline) and values.get(from_file):
            problems.append(Problem(where, inline, f"both {inline} and {from_file} are "
                                    "set", "keep one of them", f"two-{inline}"))
    problems += _check_place(where, values, allow_home=preset.kind == "seat")
    posture = values.get("posture")
    if posture:
        problem = _posture_problem(where, posture, avail)
        if problem is not None:
            problems.append(problem)
    if values.get("identity") and not avail("comms"):
        problems.append(Problem(where, "identity", "identity is ignored without comms",
                                "install moxi-comms, or leave identity out",
                                "needs-module", WARNING))
    elif preset.kind == "project" and values.get("identity") and avail("comms"):
        problems.append(Problem(
            where, "identity",
            "identity turns off this project preset's agent name sequence",
            "leave identity out to take the next free name, or use a seat preset",
            "turns-off-sequence", WARNING))
    return values, problems


def _row_problem(where, key, row, value, avail, harness=None,
                 target=None) -> Problem | None:
    """A row's problem in a preset: retired, owned, not offered on `target` (on no
    launch target of `harness` when `target` is None), or a bad value.
    `comms_tools` is checked even where a launch leaves it out."""
    if row.retired is not None:
        return Problem(where, key, f"{key} is retired", row.retired, "retired")
    if row.owned:
        return Problem(where, key, f"{key} is set by the launcher itself",
                       f"leave {key} out", "owned", ERROR, codes.REFUSED)
    if key != catalog.COMMS_TOOLS:
        why = (row.untaken(avail, harness) if target is None
               else row.unoffered(avail, harness, target))
        if why is not None:
            return Problem.of(where, key, NeedsModule(row, *why))
    try:
        row.check(value)
    except BadValue as exc:
        return Problem.of(where, key, exc)
    return None


def _check_place(where: str, values: Mapping[str, object], *, allow_home: bool
                 ) -> list[Problem]:
    named = [key for key in PLACE if catalog.is_set(values.get(key))
             and (key != HOME or allow_home)]
    if len(named) > 1:
        return [Problem(where, named[1], f"{' and '.join(named)} each name where the "
                        "session starts", "keep one of them", "two-places")]
    return []


def _check_posture_brief(posture: str, values: Mapping[str, object]) -> None:
    """The start posture's rule for the brief: a `go` launch needs a first turn to start
    on (a brief, a brief file or a handoff), and a launch under `with:<identity>` takes
    no brief, since its
    director sends the first message; a handoff there is sent first, and the director's
    message comes after it. Flags passed on carry no first turn. A replay
    (a relaunch or a resume) never comes here; a resume's brief is checked by
    `check_resume_brief`."""
    brief = bool(str(values.get("brief") or "").strip()) or catalog.is_set(
        values.get("brief_file"))
    first = brief or catalog.is_set(values.get("handoff"))
    if posture == "go" and not first:
        raise PostureBrief("brief", "posture go needs a brief: nobody is at this session "
                                    "to direct it, so with no first turn it sits idle",
                           "give it --brief, --brief-file or --handoff, or pick another "
                           "posture")
    if posture.startswith(WITH) and brief:
        who = posture[len(WITH):]
        raise PostureBrief("brief", f"posture {posture} takes no brief: {who} sends the "
                                    "first message",
                           "drop the brief, or pick go")


def check_resume_brief(posture: str, *, brief: str = "", brief_file: str = "",
                       plain: bool = False) -> None:
    """The start posture's rule for the brief a resume is given, as a launch's: one of
    `brief` and `brief_file`, not both; a resume of a `go` launch needs one, since a
    resumed session does not wake itself either, unless `plain` asks for a resume with no
    first turn whatever the posture (`moxi launcher resume --plain`, and Home's `Continue the
    last session` with an empty box);
    and a resume under `with:<identity>` takes none, since its director sends the first
    message. `posture` is the one the resumed launch was configured with, not the one a
    relaunch shows. Raises `BadValue` or `PostureBrief`."""
    if brief and catalog.is_set(brief_file):
        raise BadValue("brief", "both brief and brief_file are given", "give one of them")
    given = bool(brief.strip()) or catalog.is_set(brief_file)
    if posture == "go" and not given and not plain:
        raise PostureBrief("brief", "posture go needs a brief on a resume: a resumed "
                                    "session does not wake itself either, so with no first "
                                    "turn it sits idle",
                           "give the resume --brief or --brief-file")
    if posture.startswith(WITH) and given:
        who = posture[len(WITH):]
        raise PostureBrief("brief", f"posture {posture} takes no brief: {who} sends the "
                                    "first message",
                           "resume it without a brief")


def _posture_problem(where: str, posture: object, avail) -> Problem | None:
    if not isinstance(posture, str):
        return None
    if posture.startswith(WITH):
        if not _NAME.fullmatch(posture[len(WITH):].split("@", 1)[0] or "-"):
            return Problem(where, "posture", f"posture {posture!r} names no identity",
                           "write it as with:<identity>")
        if not avail("comms"):
            return Problem(where, "posture", "the with: posture needs comms",
                           "install moxi-comms, or use operator or go", "needs-module",
                           ERROR, codes.REFUSED)
        return None
    if posture not in POSTURES:
        return Problem(where, "posture", f"posture cannot be {posture!r}",
                       "set it to operator, go, or with:<identity>")
    return None


def _effective_roots(harness: str, values: Mapping[str, object],
                     defaults: Mapping[str, object], avail) -> dict[str, object]:
    """The effective launch roots (`profile_dir`, `usage_state_home`) for a preset over
    `defaults`, following the same layering and offered-row rules as `layered`, on the
    target a launch of it with nothing typed runs on."""
    rows = catalog.offered(harness, avail, _bare_target(values, defaults))
    effective: dict[str, object] = {"harness": harness}
    for key in ("account", "profile_dir", "usage_state_home"):
        if key not in rows:
            continue
        value = rows[key].default
        if key in defaults:
            value = _unset_as_default(rows[key], defaults[key])
        if key in values:
            value = _unset_as_default(rows[key], values[key])
        effective[key] = value
    return effective


def _check_deep(preset: Preset, values: Mapping[str, object],
                defaults: Mapping[str, object], base_harness: str, avail,
                env) -> list[Problem]:
    """The checks that read more than the file: projects, the instructions file, the
    agent role, and the Codex start-context ceiling."""
    where = preset.where
    problems: list[Problem] = []
    harness = values.get("harness") or base_harness
    roots = _effective_roots(str(harness), values, defaults, avail)
    if refused := accounts.conflict(roots, str(harness), env):
        problems.append(Problem(where, "account", refused[0], refused[1],
                                "account-conflict"))
    root = None
    key = _project_key_of(values)
    if key is not None:
        try:
            project = _get_project(key, where, avail)
            root = project.root
        except Refused as exc:
            problems.append(Problem.of(where, "project" if "project" in values else HOME,
                                       exc))
    elif values.get(HOME):
        root = _home_path(str(values[HOME]), where, problems)
    elif values.get("cwd"):
        root = values["cwd"]
    text = None
    if values.get("instructions_file"):
        try:
            text = Path(str(values["instructions_file"])).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            problems.append(Problem(where, "instructions_file", "instructions_file can't "
                                    f"be read ({exc})", "point it at a readable text file",
                                    "unreadable", ERROR, codes.REFUSED))
    elif values.get("instructions"):
        text = str(values["instructions"])
    role = values.get("agent")
    if role:
        from .compose import common

        caller_env = os.environ if env is None else env
        try:
            role_env = common.launch_env(roots, caller_env)
        except Refused as exc:
            problems.append(Problem.of(where, exc.row, exc))
            role_env = None
        if role_env is not None:
            found = roles(harness, cwd=root, env=role_env)
            if role not in found:
                problems.append(Problem(where, "agent", f"agent role {role!r} is not among "
                                        f"{harness}'s role files",
                                        "add the role's file to the harness's agents folder, "
                                        "or fix the name", "no-role", ERROR, codes.REFUSED))
    if harness == "codex" and text is not None and not _codex_instructions_hosted(
            values, avail):
        size = _codex_start_size(values, defaults, root, text, avail, env)
        if size > CODEX_START_CEILING:
            problems.append(Problem(where, "instructions", f"the identity block and "
                                    f"instructions come to {size} characters, past the "
                                    f"{CODEX_START_CEILING} of Codex start context turns "
                                    "gives the launcher", "shorten the instructions; turns "
                                    "cuts what passes and marks the cut", "too-long",
                                    WARNING))
    return problems


def _codex_instructions_hosted(values, avail) -> bool:
    """Whether a Codex seat's instructions travel as the thread's developer instructions
    here, outside the start context: turns' Codex host can start, and a seat with a comms
    name has a comms whose wrapper takes the file (`comms_codex_instructions`). The
    composer decides again at each launch (`compose.codex.carries_instructions`)."""
    if not avail("turns") or codex_host() is None:
        return False
    named = bool(values.get("identity")) and avail("comms")
    return not named or comms_codex_instructions()


def _codex_start_size(values, defaults, root, text, avail, env) -> int:
    from .compose.common import identity_block, launch_lines, seat_text

    posture = values.get("posture") or defaults.get("posture") or ""
    identity = values.get("identity") if avail("comms") else None
    block = identity_block(
        cwd=str(root or os.getcwd()), project_key=_project_key_of(values),
        identity=identity, scope=values.get("scope") if identity else None,
        handoff_dir=Layout(MODULE).data_dir(env) / "handoffs", agent_role=None)
    launch = launch_lines(session_id="00000000-0000-0000-0000-000000000000",
                          posture=str(posture))
    return len(seat_text(block, text, launch))


# -- writing a preset -----------------------------------------------------------------

#: The rows whose text a preset may write inline. The page is never sent that text, so
#: a save keeps it byte for byte unless the save sets or clears the row.
INLINE_TEXT = ("brief", "instructions")
#: The one row a preset may hold as an empty list, `[]`: there an empty list says that
#: the launch itself leaves nothing out, over a list `[defaults]` gives. What its
#: project leaves out stays out.
EMPTY_LIST_ROW = "start_text_off"
#: A value in a save's `was` that says only that the row was there: the page reads
#: some rows' names but can't send their values back.
UNSPELLED = object()
#: The text a bool row takes, as the command line reads it.
_TRUE = ("true", "yes", "on", "1")
_FALSE = ("false", "no", "off", "0")


class PresetChanged(Refused):
    """A save or a remove whose table in the file differs from the one the caller read
    (`was`), or is gone from it. `rows` names the rows that differ."""

    code = "preset-changed"
    exit_code = codes.TEMPFAIL

    def __init__(self, where: str, rows: Sequence[str], *, gone: bool = False):
        self.rows = tuple(rows)
        if gone:
            what = f"{where} is no longer in the presets file"
        else:
            verb = "differs" if len(self.rows) == 1 else "differ"
            what = (f"{where} has changed in the presets file since it was read: "
                    f"{', '.join(self.rows)} {verb}")
        super().__init__(None, what, "reopen it, which reads it as the file holds it now, "
                                     "and save again")


class PresetExists(Refused):
    """A new preset, or a rename, takes a name its kind already holds."""

    code = "preset-exists"

    def __init__(self, kind: str, name: str, *, where: str | None = None):
        if kind == "attachment":
            super().__init__(None, f"the child attachment {where} already exists",
                             "edit that attachment, or detach it first")
            return
        what = {"seat": "seat", "project": "project preset",
                "child": "user child preset"}.get(kind, f"{kind} preset")
        super().__init__(None, f"a {what} named {name!r} already exists",
                         "pick another name, or edit that one")


class DottedPreset(Refused):
    """A rename of a preset the file writes as dotted keys (`seat.NAME.model = ...`, or
    `NAME.model = ...` under `[seat]`, or `seat.NAME = {...}`), or the clearing of its
    every row when that would take it out of the file: neither can be done in its
    place."""

    code = "dotted-preset"

    def __init__(self, where: str, what: str):
        super().__init__(None, f"{where} is written with dotted keys, not as a [{where}] "
                               f"table, so it can't be {what} in its place",
                         f"write it as a [{where}] table, then save again")


class Unsaved(Refused):
    """A save whose table fails its check at level `error`: nothing is written.
    `problems` is every problem the table meets; it refuses, and exits, as the first
    error does."""

    def __init__(self, problems: Sequence[Problem]):
        self.problems = tuple(problems)
        first = next(p for p in self.problems if p.level == ERROR)
        self.code, self.exit_code = first.code, first.exit_code
        super().__init__(first.key, f"{first.where}: {first.problem}", first.hint)


class PresetsBusy(Refused):
    """The presets file's lock stayed held past the wait."""

    code = "busy"
    exit_code = codes.TEMPFAIL

    def __init__(self, holder: int | None):
        who = f"pid {holder}" if holder else "another process"
        super().__init__(None, f"the presets file is locked by {who}",
                         "try again in a moment")


@dataclass(frozen=True)
class Saved:
    """What a save left: the preset as the file now holds it, whether the file changed,
    whether the save made it (`is_new`), and the warnings the preset meets."""

    preset: Preset
    changed: bool
    warnings: tuple[Problem, ...] = ()
    is_new: bool = False


@dataclass(frozen=True)
class ChildTable:
    """One writable child table. `parent` is `child` for a top-level definition,
    `defaults` for a default attachment, or `seat`/`project` for an attachment under
    `preset`."""

    parent: str
    child: str
    preset: str | None = None

    @classmethod
    def definition(cls, name: str) -> "ChildTable":
        return cls("child", name)

    @classmethod
    def attachment(cls, parent: str, child: str, preset: str | None = None
                   ) -> "ChildTable":
        return cls(parent, child, preset)

    @property
    def where(self) -> str:
        if self.parent == "child":
            return f"child.{self.child}"
        if self.parent == "defaults":
            return f"defaults.child.{self.child}"
        return f"{self.parent}.{self.preset}.child.{self.child}"


@dataclass(frozen=True)
class ChildSaved:
    """What a child-table save left: its reference, own structured values, whether the
    file changed, whether the table was made, and the candidate file's warnings."""

    table: ChildTable
    values: Mapping[str, object]
    changed: bool
    warnings: tuple[Problem, ...] = ()
    is_new: bool = False


class _Unchanged(Exception):
    """Raised inside the edit block when a save would change nothing."""


def save(kind: str, name: str | Callable[[Presets], tuple[str, Mapping[str, object]]],
         values: Mapping[str, object] = MappingProxyType({}),
         cleared: Sequence[str] = (), was: Mapping[str, object] | None = None, *,
         create: bool = False, old_name: str | None = None,
         start_from: str | None = None,
         child_values: Mapping[str, Mapping[str, object]] | None = None,
         detached_children: Sequence[str] = (),
         was_children: Mapping[str, Mapping[str, object]] | None = None,
         env: Mapping[str, str] | None = None,
         available: Callable[[str], bool] | None = None) -> Saved:
    """Write the `[<kind>.<name>]` table: the rows in `values` set, the rows in `cleared`
    removed with their lines, every other key the table holds kept as it is, an inline
    brief or instructions among them, byte for byte. A preset holds only the rows set in
    it: nothing from `[defaults]` or the shipped values is copied in, and a value the
    same as the layers under it is written all the same.

    Instead of a name and values, an upsert can take a function that returns both
    from the presets read under the lock. If the function raises, nothing is written.

    A value given as text is read as its row's type, as the command line reads it; a list
    goes as it is. An empty value (None, "" or []) is refused: a row cleared is named in
    `cleared`; the one exception is `[]` for `EMPTY_LIST_ROW`, written as it is. `create`
    asks for a new preset, refused `preset-exists` when the name is taken; it starts
    with no rows set, or with `start_from`'s own keys (`seat.NAME` or `project.NAME`),
    copied as that table writes them. Without `create`, a preset the
    file lacks is made, as `moxi launcher presets set` does. `old_name` renames: the
    table is renamed in its place and changed in the same locked edit, refused
    `preset-exists` when the new name is taken.

    `was` is the table as the caller read it (spelled as `/api/presets` spells it, or
    typed); when given, a table in the file that differs from it, or is gone, refuses
    `preset-changed` naming the rows that differ. An inline brief or instructions, and a
    row `was` gives as `UNSPELLED`, is compared by whether it is there, since its text is
    never sent.

    A preset the file writes as dotted keys (`seat.NAME.model = ...`, or `NAME.model =
    ...` under `[seat]`) is edited as those keys, in their place: a new key goes beside
    the preset's first key, written the same way. Renaming one, or clearing its every
    row when that would take it out of the file, is refused `dotted-preset`, since it
    can't be done in its place; Start from copies its keys into the new table.

    `child_values` gives complete nested attachment tables to save with the flat rows;
    a child it does not name is preserved, and `detached_children` removes only the
    named attachments. `was_children` applies the optimistic check to the nested map.

    The complete candidate file is reloaded and checked; an error the edit introduces
    refuses the save (`Unsaved`) and nothing is written. Errors already present
    elsewhere in the file do not block the edit. The write is one
    `moxi.files.edit_toml` block under `presets.toml.lock`, which reads the file again
    inside the lock and keeps every other byte: a changed key keeps its place and
    comment, a new key goes after the table's last key, a new preset goes at the file's
    end, and a save that changes nothing writes nothing. Raises `Refused` for a refusal,
    `PresetsBusy` for a lock held past its wait, and `ConfigError` for a file that is
    not TOML or holds what `read` refuses."""
    _known_kind(kind)
    avail = _avail(available)
    cleared = list(dict.fromkeys(cleared))
    child_values = dict(child_values or {})
    detached_children = list(dict.fromkeys(detached_children))
    if not callable(name):
        _given_ok(values, cleared)
    overlap = set(child_values) & set(detached_children)
    if overlap:
        child = sorted(overlap)[0]
        raise BadValue(f"child.{child}", f"child.{child} is both saved and detached",
                       "save it or detach it")
    if callable(name) and (values or create or old_name is not None):
        raise BadValue(None, "a prepared save chooses its own name and values",
                       "give only the preparing function for a named upsert")
    if create and (was is not None or old_name is not None and old_name != name):
        raise BadValue(None, "a new preset is read from nothing and renames nothing",
                       "drop was and old_name, or save without create")
    if start_from is not None and not create:
        raise BadValue(None, "start from goes with a new preset only",
                       "save it with create, or drop start from")
    file = path(env)
    entered = False
    kept: list = []
    try:
        with files.edit_toml(file) as doc:
            entered = True
            before = doc.as_string()
            found = read(file, env=env)
            if callable(name):
                name, values = name(found)
                _given_ok(values, cleared)
            source = name if old_name is None else old_name
            renamed = source != name
            table = found.table(kind)
            held = None if create else table.get(source)
            if (create or renamed) and name in table:
                raise PresetExists(kind, name)
            if held is None and was is not None:
                raise PresetChanged(f"{kind}.{source}", list(was), gone=True)
            if held is None and renamed:
                raise UnknownPreset(kind, source)
            if held is not None and was is not None:
                differ = _differ(held.values, was, _harness_of(held.values, found))
                if differ:
                    raise PresetChanged(held.where, differ)
            if held is not None and was_children is not None:
                differ = _child_differ(held.children, was_children, "child")
                if differ:
                    raise PresetChanged(held.where, differ)
            origin = _start(found, start_from) if start_from is not None else held
            base = dict(origin.values) if origin is not None else {}
            harness = _harness_of({**base, **values}, found, cleared)
            new = {key: value for key, value in base.items() if key not in cleared}
            typed = {key: _typed_value(kind, harness, key, value)
                     for key, value in values.items()}
            new.update(typed)
            preset = Preset(kind, name, MappingProxyType(new))
            problems = check_preset(preset, defaults=found.defaults, env=env,
                                    available=avail)
            if any(problem.level == ERROR for problem in problems):
                raise Unsaved(problems)
            if held is not None:
                _edit_table(doc, kind, source, name, held.values, typed, cleared)
            else:
                _add_table(doc, kind, name, origin, typed, cleared)
            _save_attachments(doc, kind, name, held.children if held is not None else {},
                              child_values, detached_children)
            if doc.as_string() == before:
                kept[:] = [held or preset, problems, False]
                raise _Unchanged
            current_problems = _all_problems(found, env, avail, per_where=True)
            candidate, all_problems = _candidate(doc, env=env, available=avail)
            if errors := _new_errors(current_problems, all_problems):
                raise Unsaved(errors)
            saved = candidate.get(kind, name)
            warnings = [problem for problem in all_problems
                        if problem.level == WARNING and problem.where in
                        (saved.where, "defaults")]
            kept[:] = [saved, warnings, held is None]
    except _Unchanged:
        return Saved(kept[0], changed=False, warnings=tuple(kept[1]), is_new=False)
    except files.LockTimeout as exc:
        raise PresetsBusy(exc.holder) from None
    except ValueError as exc:
        if entered:
            raise
        raise ConfigError(file, None, f"is not valid TOML ({exc})",
                          "correct the file's TOML syntax") from None
    return Saved(kept[0], changed=True, warnings=tuple(kept[1]), is_new=kept[2])


def remove(kind: str, name: str, *, was: Mapping[str, object] | None = None,
           env: Mapping[str, str] | None = None,
           available: Callable[[str], bool] | None = None) -> Preset:
    """Take the `[<kind>.<name>]` table out of the file whole, keeping every other byte,
    and return the preset as it was. The comments under its last key stay where they
    were, since they sit above the next table's header; a preset written as dotted keys
    goes with its key lines, every comment between them kept. `was`, when given, refuses
    `preset-changed` as `save` does. A preset the file lacks refuses `no-preset`. The
    edit, the lock and the errors are `save`'s."""
    _known_kind(kind)
    avail = _avail(available)
    file = path(env)
    entered = False
    try:
        with files.edit_toml(file) as doc:
            entered = True
            found = read(file, env=env)
            held = found.table(kind).get(name)
            if held is None and was is not None:
                raise PresetChanged(f"{kind}.{name}", list(was), gone=True)
            if held is None:
                raise UnknownPreset(kind, name)
            if was is not None:
                differ = _differ(held.values, was, _harness_of(held.values, found))
                if differ:
                    raise PresetChanged(held.where, differ)
            current_problems = _all_problems(found, env, avail, per_where=True)
            _drop_table(doc, kind, name)
            _, problems = _candidate(doc, env=env, available=avail)
            if errors := _new_errors(current_problems, problems):
                raise Unsaved(errors)
    except files.LockTimeout as exc:
        raise PresetsBusy(exc.holder) from None
    except ValueError as exc:
        if entered:
            raise
        raise ConfigError(file, None, f"is not valid TOML ({exc})",
                          "correct the file's TOML syntax") from None
    return held


def _save_attachments(doc, kind: str, name: str,
                      held: Mapping[str, Mapping[str, object]],
                      saved: Mapping[str, Mapping[str, object]],
                      detached: Sequence[str]) -> None:
    """Apply complete attachment tables and explicit detaches under one preset."""
    from . import children

    table = ChildTable.attachment(kind, "", name)
    owner = _child_owner(doc, table, create=bool(saved))
    for child, values in saved.items():
        if "from" in values:
            raise children.ChildRefused(
                "child-key", child, f"an attachment for child.{child} cannot set from",
                f"set from in [child.{child}], or remove it from the attachment")
        if child in held:
            _edit_child_values(owner[child], held[child], values)
        else:
            owner[child] = _mapping_copy(values)
            _separate_nested_table(doc, owner[child])
    if owner is not None:
        for child in detached:
            if child in owner:
                del owner[child]


def _known_child_table(table: ChildTable) -> None:
    from . import children

    if table.parent not in (children.TABLE, "defaults", *KINDS):
        raise BadValue(None, f"no child-table parent is named {table.parent!r}",
                       "give child, defaults, seat or project")
    if not _NAME.fullmatch(table.child):
        raise BadValue(None, f"{table.child!r} is not a child preset's name",
                       "start with a letter or digit and use letters, digits, dot, "
                       "underscore or hyphen")
    if table.parent in KINDS and not table.preset:
        raise BadValue(None, f"a {table.parent} child table names no preset",
                       f"name the {table.parent} preset")
    if table.parent not in KINDS and table.preset is not None:
        raise BadValue(None, f"{table.parent} child tables have no preset name",
                       "drop the preset name")


def _child_held(found: Presets, table: ChildTable) -> Mapping[str, object] | None:
    if table.parent == "child":
        return found.children.get(table.child)
    if table.parent == "defaults":
        return found.default_children.get(table.child)
    preset = found.table(table.parent).get(str(table.preset))
    if preset is None:
        raise UnknownPreset(table.parent, str(table.preset))
    return preset.children.get(table.child)


def _child_owner(doc, table: ChildTable, *, create: bool):
    """The TOML mapping that owns `table.child`, making its ancestor tables when
    `create`. The named seat or project already exists when this is called."""
    if table.parent == "child":
        keys = ("child",)
    elif table.parent == "defaults":
        keys = ("defaults", "child")
    else:
        keys = (table.parent, str(table.preset), "child")
    owner = doc
    for key in keys:
        if key not in owner:
            if not create:
                return None
            owner[key] = {}
        owner = owner[key]
    return owner


def _mapping_copy(values: Mapping[str, object]) -> dict[str, object]:
    return {key: (_mapping_copy(value) if isinstance(value, Mapping)
                  else list(value) if isinstance(value, list) else value)
            for key, value in values.items()}


def _child_differ(held: Mapping[str, object], was: Mapping[str, object],
                  prefix: str = "") -> list[str]:
    out: list[str] = []
    for key in [*held, *(key for key in was if key not in held)]:
        name = f"{prefix}.{key}" if prefix else key
        if (key in held) != (key in was):
            out.append(name)
        elif isinstance(held[key], Mapping) and isinstance(was[key], Mapping):
            out.extend(_child_differ(held[key], was[key], name))
        elif not _same(held[key], was[key]):
            out.append(name)
    return out


def _clear_child_value(values: dict[str, object], name: str) -> None:
    group, dot, key = name.partition(".")
    if not dot:
        values.pop(group, None)
        return
    nested = values.get(group)
    if isinstance(nested, dict):
        nested.pop(key, None)
        if not nested:
            values.pop(group, None)


def _merge_child_values(held: Mapping[str, object], values: Mapping[str, object],
                        cleared: Sequence[str]) -> dict[str, object]:
    new = _mapping_copy(held)
    for name in cleared:
        _clear_child_value(new, name)
    for key, value in values.items():
        if key == "report" and isinstance(value, Mapping):
            report = new.setdefault("report", {})
            if isinstance(report, dict):
                report.update(_mapping_copy(value))
            else:
                new[key] = _mapping_copy(value)
        else:
            new[key] = (_mapping_copy(value) if isinstance(value, Mapping)
                        else list(value) if isinstance(value, list) else value)
    return new


def _edit_child_values(table, old: Mapping[str, object], new: Mapping[str, object]) -> None:
    """Edit one child table to `new`, preserving every unchanged item and comment."""
    for key in old:
        if key not in new and key in table:
            del table[key]
    for key, value in new.items():
        before = old.get(key)
        if key == "report" and isinstance(before, Mapping) and isinstance(value, Mapping):
            _edit_child_values(table[key], before, value)
        elif key not in old or not _same(before, value):
            table[key] = value


def _tables_in_order(container):
    """The document's header-bearing TOML tables in their written order."""
    body = getattr(container, "body", None)
    if body is None:
        body = getattr(getattr(container, "value", None), "body", ())
    for key, item in body:
        if key is None or not hasattr(item, "is_super_table"):
            continue
        if not item.is_super_table():
            yield item
        yield from _tables_in_order(item)


def _separate_nested_table(doc, table) -> None:
    """Keep one blank line between a new nested table and the next table header."""
    found = False
    for item in _tables_in_order(doc):
        if found:
            if not item.trivia.indent.startswith("\n"):
                item.trivia.indent = "\n" + item.trivia.indent
            return
        found = item is table


def _new_errors(before: Sequence[Problem], after: Sequence[Problem]) -> list[Problem]:
    """Errors in `after` that were not already present in `before`.

    A check can rediscover a pre-existing error while an unrelated table is edited. Its
    stable identity is its location, the child it belongs to, its refusal code and
    problem text, which carries any base a `from` refusal names; hints and exit codes
    only describe that same refusal. The lists compare as multisets: a second copy
    of an error already present once is a new error.
    """
    from collections import Counter

    held: Counter = Counter(
        (problem.where, problem.child, problem.code, problem.problem)
        for problem in before if problem.level == ERROR)
    out: list[Problem] = []
    for problem in after:
        if problem.level != ERROR:
            continue
        identity = (problem.where, problem.child, problem.code, problem.problem)
        if held[identity]:
            held[identity] -= 1
        else:
            out.append(problem)
    return out


def _candidate(doc, *, env: Mapping[str, str] | None,
               available: Callable[[str], bool]) -> tuple[Presets, list[Problem]]:
    """Reload and check the complete TOML candidate without replacing the user's file,
    keeping every child refusal under each of its contexts."""
    text = doc.as_string()
    with tempfile.TemporaryDirectory(prefix="moxi-presets-") as candidate_dir:
        candidate = Path(candidate_dir) / FILE
        files.atomic_write(candidate, text)
        found = read(candidate, env=env)
        return found, _all_problems(found, env, available, per_where=True)


def save_child(table: ChildTable, values: Mapping[str, object],
               cleared: Sequence[str] = (), was: Mapping[str, object] | None = None, *,
               create: bool = False, env: Mapping[str, str] | None = None,
               available: Callable[[str], bool] | None = None) -> ChildSaved:
    """Save one top-level child definition or nested attachment in one locked edit.

    `values` is structured: booleans, integers and lists are already typed, and report
    values sit under `report`. Submitted values replace their keys, `cleared` removes
    dotted keys such as `report.to`, and unmentioned keys stay. `was` is the table the
    caller read and supplies the optimistic check. `create` refuses an existing user
    table. Attachments refuse `from`.

    The complete candidate is reloaded through `read` and checked through `check` before
    the editor replaces any bytes. A failed parse, stale table or child problem added by
    the edit leaves the presets file unchanged. Pre-existing errors do not block an
    unrelated edit."""
    _known_child_table(table)
    avail = _avail(available)
    cleared = list(dict.fromkeys(cleared))
    for key in cleared:
        if key in values:
            raise BadValue(key, f"{key} is both set and cleared", "set it or clear it")
    file = path(env)
    entered = False
    outcome: list[object] = []
    try:
        with files.edit_toml(file) as doc:
            entered = True
            before = doc.as_string()
            found = read(file, env=env)
            held = _child_held(found, table)
            if create and held is not None:
                if table.parent == "child":
                    raise PresetExists("child", table.child)
                raise PresetExists("attachment", table.child, where=table.where)
            if held is None and was is not None:
                raise PresetChanged(table.where, list(was), gone=True)
            if held is not None and was is not None:
                differ = _child_differ(held, was)
                if differ:
                    raise PresetChanged(table.where, differ)
            old = held or {}
            new = _merge_child_values(old, values, cleared)
            if table.parent != "child" and "from" in new:
                from . import children

                raise children.ChildRefused(
                    "child-key", table.child,
                    f"an attachment for child.{table.child} cannot set from",
                    f"set from in [child.{table.child}], or remove it from the attachment")
            owner = _child_owner(doc, table, create=True)
            if held is None:
                owner[table.child] = new
                if table.parent != "child":
                    _separate_nested_table(doc, owner[table.child])
            else:
                _edit_child_values(owner[table.child], held, new)
            if doc.as_string() == before:
                outcome[:] = [MappingProxyType(_mapping_copy(old)), [], False, False]
                raise _Unchanged
            current_problems = _all_problems(found, env, avail, per_where=True)
            candidate, problems = _candidate(doc, env=env, available=avail)
            if errors := _new_errors(current_problems, problems):
                raise Unsaved(errors)
            saved = _child_held(candidate, table)
            assert saved is not None
            changed = doc.as_string() != before
            warnings = [problem for problem in problems if problem.level == WARNING]
            outcome[:] = [MappingProxyType(_mapping_copy(saved)), warnings,
                          held is None, changed]
            if not changed:
                raise _Unchanged
    except _Unchanged:
        return ChildSaved(table, outcome[0], changed=False,
                          warnings=tuple(outcome[1]), is_new=False)
    except files.LockTimeout as exc:
        raise PresetsBusy(exc.holder) from None
    except ValueError as exc:
        if entered:
            raise
        raise ConfigError(file, None, f"is not valid TOML ({exc})",
                          "correct the file's TOML syntax") from None
    return ChildSaved(table, outcome[0], changed=bool(outcome[3]),
                      warnings=tuple(outcome[1]), is_new=bool(outcome[2]))


def remove_child(table: ChildTable, *, was: Mapping[str, object] | None = None,
                 env: Mapping[str, str] | None = None,
                 available: Callable[[str], bool] | None = None) -> Mapping[str, object]:
    """Remove one user child definition or detach one nested child table. The complete
    candidate passes the same check as `save_child` before any bytes are replaced. An
    unrelated error already in the file does not block the removal."""
    _known_child_table(table)
    avail = _avail(available)
    file = path(env)
    entered = False
    removed: Mapping[str, object] | None = None
    try:
        with files.edit_toml(file) as doc:
            entered = True
            found = read(file, env=env)
            held = _child_held(found, table)
            if held is None and was is not None:
                raise PresetChanged(table.where, list(was), gone=True)
            if held is None:
                if table.parent == "child":
                    from . import children

                    raise children.ChildRefused("unknown-child", table.child,
                                                f"no user child preset is named "
                                                f"{table.child!r}",
                                                "moxi launcher presets list child shows "
                                                "the user child presets")
                raise BadValue(None, f"{table.where} is not attached",
                               "attach it before detaching it")
            if was is not None:
                differ = _child_differ(held, was)
                if differ:
                    raise PresetChanged(table.where, differ)
            removed = MappingProxyType(_mapping_copy(held))
            current_problems = _all_problems(found, env, avail, per_where=True)
            owner = _child_owner(doc, table, create=False)
            del owner[table.child]
            candidate, problems = _candidate(doc, env=env, available=avail)
            if errors := _new_errors(current_problems, problems):
                raise Unsaved(errors)
    except files.LockTimeout as exc:
        raise PresetsBusy(exc.holder) from None
    except ValueError as exc:
        if entered:
            raise
        raise ConfigError(file, None, f"is not valid TOML ({exc})",
                          "correct the file's TOML syntax") from None
    assert removed is not None
    return removed


def spelling(row: catalog.Row | None, value: object) -> tuple[str | None, list[str] | None]:
    """`(value, items)`: one value of `row` as the command line spells it, which is how
    the page is sent a preset's values. A list's items (None for an empty one), any other
    value's text: `true`/`false`, a number's digits, a string as it is; None for a value
    that sets nothing (None, "", or a switch with an optional value that is off)."""
    if isinstance(value, (list, tuple)):
        return None, [str(item) for item in value] or None
    if row is not None and row.optional_value and value is False:
        return None, None
    if value is None or value == "":
        return None, None
    if isinstance(value, bool):
        return ("true" if value else "false"), None
    return str(value), None


def _typed_text(row: catalog.Row, value: str) -> object:
    """`value`, text, read as `row`'s type as the command line reads it: a bool from
    true or false (yes/no, on/off and 1/0 too), a number from its digits, a list from
    one TOML list, any other type as the text. A row whose flag takes an optional value
    reads `true` and `false` as the bare flag on and off. Raises `BadValue`."""
    import tomllib

    name = row.name
    if row.optional_value and value in ("true", "false"):
        return value == "true"
    if row.type == "bool":
        word = value.strip().lower()
        if word in _TRUE + _FALSE:
            return word in _TRUE
        raise BadValue(name, f"cannot be {value!r}, which is not a bool",
                       "give true or false (yes/no, on/off and 1/0 also do)")
    if row.type in ("int", "float"):
        what = "an int" if row.type == "int" else "a float"
        try:
            return int(value) if row.type == "int" else float(value)
        except ValueError:
            raise BadValue(name, f"cannot be {value!r}, which is not {what}",
                           f"give {what}") from None
    if row.type == "list":
        try:
            return tomllib.loads(f"v = {value}")["v"]
        except tomllib.TOMLDecodeError:
            raise BadValue(name, f"cannot be {value!r}, which is not one TOML list",
                           "give the whole list as one TOML value, such as "
                           "'[\"a\", \"b\"]'") from None
    return value


def _typed_child_spec(name: str, spec, value: str) -> object:
    """CLI text read through one child `KeySpec`. Candidate validation applies its
    bounds, enum choices and cross-key rules."""
    import tomllib

    if spec.kind == "bool":
        word = value.strip().lower()
        if word in _TRUE + _FALSE:
            return word in _TRUE
        raise BadValue(name, f"cannot be {value!r}, which is not a bool",
                       "give true or false (yes/no, on/off and 1/0 also do)")
    if spec.kind == "int":
        try:
            return int(value)
        except ValueError:
            raise BadValue(name, f"cannot be {value!r}, which is not an int",
                           "give an int") from None
    if spec.kind == "list":
        try:
            found = tomllib.loads(f"v = {value}")["v"]
        except tomllib.TOMLDecodeError:
            raise BadValue(name, f"cannot be {value!r}, which is not one TOML list",
                           "give the whole list as one TOML value, such as "
                           "'[\"a\", \"b\"]'") from None
        if not isinstance(found, list):
            raise BadValue(name, f"cannot be {value!r}, which is not one TOML list",
                           "give the whole list as one TOML value")
        return found
    return value


def typed_child_values(values: Mapping[str, str], *,
                       found: Presets | None = None) -> dict[str, object]:
    """Dotted command-line child values parsed to the structured write contract.

    Child and report keys use `children.KeySpec`; catalog rows use the defaults harness'
    authoritative row type. `report.to=x` becomes `{"report": {"to": "x"}}`."""
    from . import children

    current = found if found is not None else read()
    harness = _harness_of({}, current)
    out: dict[str, object] = {}
    report: dict[str, object] = {}
    for name, value in values.items():
        group, dot, key = name.partition(".")
        if dot:
            if group != "report" or "." in key or key not in children.REPORT_KEYS:
                raise BadValue(name, f"{name} is no key a child's report takes",
                               "the report keys are " + ", ".join(children.REPORT_KEYS))
            report[key] = _typed_child_spec(name, children.REPORT_KEYS[key], value)
            continue
        spec = children.KEYS.get(name)
        if spec is not None:
            out[name] = _typed_child_spec(name, spec, value)
            continue
        row = _row_of(harness, name)
        if row is None or row.retired is not None:
            raise BadValue(name, f"{name} is no key a child takes",
                           "moxi launcher catalog lists the rows a child may set")
        out[name] = _typed_text(row, value)
    if report:
        out["report"] = report
    return out


def _known_kind(kind: str) -> None:
    if kind not in KINDS:
        raise BadValue(None, f"no preset kind is named {kind!r}",
                       f"give one of {', '.join(KINDS)}")


def _given_ok(values: Mapping[str, object], cleared: Sequence[str]) -> None:
    """Refuse a row both set and cleared, and an empty value, but for `[]` in
    `EMPTY_LIST_ROW`."""
    for key in cleared:
        if key in values:
            raise BadValue(key, f"{key} is both set and cleared", "set it or clear it")
    for key, value in values.items():
        if key == EMPTY_LIST_ROW and isinstance(value, list) and not value:
            continue
        if value is None or value == "" or value == []:
            raise BadValue(key, f"{key} is empty, and a preset holds no empty value",
                           f"clear {key} to leave it to the layers under the preset")


def _start(found: Presets, start_from: str) -> Preset:
    """The preset `start_from` (`seat.NAME` or `project.NAME`) names."""
    kind, _, name = start_from.partition(".")
    if kind not in KINDS or not name:
        raise BadValue(None, f"start from {start_from!r} names no preset",
                       "write it seat.NAME or project.NAME")
    return found.get(kind, name)


def _harness_of(values: Mapping[str, object], found: Presets,
                cleared: Sequence[str] = ()) -> str:
    """The harness a table's rows are read for: its own `harness` (unless cleared), else
    `[defaults]`', else the shipped one."""
    own = values.get("harness") if "harness" not in cleared else None
    for harness in (own, found.defaults.get("harness")):
        if isinstance(harness, str) and harness:
            return harness
    return str(catalog.launcher()["harness"].default)


def _row_of(harness: str, key: str) -> catalog.Row | None:
    if harness in catalog.HARNESSES:
        return catalog.row(harness, key)
    return catalog.launcher().rows.get(key)


def _typed_value(kind: str, harness: str, key: str, value: object) -> object:
    """A value as the table writes it: text read as its row's type, `listed`'s `true` or
    `false` as the bool; anything else, and a key no row of `harness` has (a seat's
    `home`, or one the check refuses), as given."""
    if key == LISTED and value in ("true", "false"):
        return value == "true"
    row = None if (kind == "seat" and key == HOME) else _row_of(harness, key)
    if row is None or not isinstance(value, str):
        return value
    return _typed_text(row, value)


def _differ(held: Mapping[str, object], was: Mapping[str, object],
            harness: str) -> list[str]:
    """The rows whose value in the file (`held`) differs from `was`, in file order: one
    only one of them holds, or whose spellings differ. An inline brief or instructions,
    and a row `was` gives as `UNSPELLED`, differs only by being there or not."""
    out = []
    for key in [*held, *(key for key in was if key not in held)]:
        if (key in held) != (key in was):
            out.append(key)
        elif key not in INLINE_TEXT and was[key] is not UNSPELLED:
            row = _row_of(harness, key)
            if spelling(row, held[key]) != spelling(row, was[key]):
                out.append(key)
    return out


def _same(old: object, new: object) -> bool:
    return type(old) is type(new) and old == new


def _dotted(doc, kind: str, name: str) -> bool:
    """Whether the document writes `[<kind>.<name>]`, in whole or in part, as dotted keys:
    `<kind>.<name>.<key> = ...` at the top, or `<name>.<key> = ...` under `[<kind>]`.
    tomlkit keeps each such line as its own entry, so the preset is edited through the
    document's view of it, not one entry of a body."""
    for key, item in doc.body:
        if key is None or key.key != kind or not hasattr(item, "value"):
            continue
        body = getattr(item.value, "body", None)
        if not isinstance(body, list):
            continue
        for child, _ in body:
            if child is not None and child.key == name and (key.is_dotted()
                                                            or child.is_dotted()):
                return True
    return False


def _located(doc, kind: str, name: str):
    """`(at, container, index)`: where the document's `[<kind>.<name>]` sits, at `index`
    in the body of the `<kind>` table that holds it, that table being entry `at` of the
    document's body."""
    for at, (key, item) in enumerate(doc.body):
        if key is None or key.is_dotted() or key.key != kind or not hasattr(item, "value"):
            continue
        container = item.value
        for index, (child, _) in enumerate(container.body):
            if child is not None and child.key == name:
                return at, container, index
    raise KeyError(f"{kind}.{name}")


def _edit_table(doc, kind: str, source: str, name: str, held: Mapping[str, object],
                typed: Mapping[str, object], cleared: Sequence[str]) -> None:
    """Change the table `[<kind>.<source>]` in its place: renamed to `name`, each cleared
    key removed with its line, each value set that differs from the file's (a key the
    table holds keeps its place and comment; a new one goes after its last key). A table
    written as dotted keys is edited through the document's view of it; renaming it, or
    clearing its every row when that would take it out of the file, refuses
    `DottedPreset`."""
    if _dotted(doc, kind, source):
        where = f"{kind}.{source}"
        if source != name:
            raise DottedPreset(where, "renamed")
        view = doc[kind][source]
        inline = type(view).__name__ == "InlineTable"
        if not inline and not typed and all(key in cleared for key in held):
            raise DottedPreset(where, "left with no rows")
        for key in cleared:
            if key in held:
                del view[key]
        for key, value in typed.items():
            if key not in held or not _same(held[key], value):
                view[key] = value
        return
    _, container, index = _located(doc, kind, source)
    table = container.body[index][1]
    if source != name:
        if hasattr(table, "invalidate_display_name"):
            table.invalidate_display_name()
        container._replace(source, name, table)
    for key in cleared:
        if key in held:
            del table[key]
    for key, value in typed.items():
        if key not in held or not _same(held[key], value):
            _put_key(table, key, value)


def _add_table(doc, kind: str, name: str, origin: Preset | None,
               typed: Mapping[str, object], cleared: Sequence[str]) -> None:
    """Write the new table `[<kind>.<name>]` at the file's end: the own keys of `origin`
    (the preset it starts from) as that table writes them, less those cleared, then the
    values set."""
    import copy

    body: dict[str, object] = {}
    if origin is not None:
        own = _own_items(doc, origin.kind, origin.name)
        for key in origin.values:
            if key not in cleared and key not in typed:
                body[key] = copy.deepcopy(own.item(key))
    body.update(typed)
    tables = [item for key, item in doc.body
              if key is not None and not key.is_dotted() and key.key == kind]
    if tables and tables[-1].as_string().lstrip().startswith("{"):
        tables[-1][name] = body
    else:
        doc.append(kind, {name: body})


def _own_items(doc, kind: str, name: str):
    """The tomlkit container of `[<kind>.<name>]`'s own keys, as the file writes them, in
    whichever form it is written."""
    if _dotted(doc, kind, name):
        view = doc[kind][name]
        held = getattr(view, "_internal_container", None)
        return view.value if held is None else held
    _, container, index = _located(doc, kind, name)
    return container.body[index][1].value


def _drop_table(doc, kind: str, name: str) -> None:
    """Take `[<kind>.<name>]` out of the document. The comments after its last key, with
    what follows them, stay where they were, since they sit above the next table's
    header. A `[<kind>.<x>]` table in tomlkit sits in a `<kind>` table that writes no
    header of its own unless its body holds more than tables, so they go: before the next
    table of that body, as text ahead of its header; else after the table before it in
    that body; else, the body holding no other table, in the document's body in place of
    the `<kind>` table. A table written as dotted keys goes with its key lines, every
    other line between them kept."""
    if _dotted(doc, kind, name):
        del doc[kind][name]
        return
    at, container, index = _located(doc, kind, name)
    owner = doc.body[at][1]
    tail = _tail(container.body[index][1])
    container.remove(name)
    if not tail:
        return
    if not getattr(owner, "is_super_table", lambda: False)():
        _put_back(container, index, tail)
        return
    tables = [(i, item) for i, (key, item) in enumerate(container.body)
              if key is not None and hasattr(item, "trivia")]
    after = [item for i, item in tables if i > index]
    before = [item for i, item in tables if i < index]
    if after:
        after[0].trivia.indent = ("".join(item.as_string() for _, item in tail)
                                  + after[0].trivia.indent)
    elif before:
        before[-1].value._body.extend(tail)
    else:
        doc._remove_at(at)
        _put_back(doc, at, tail)


def _put_back(container, index: int, entries: list) -> None:
    """Put `entries` (key-less body entries) in place of the empty entry `remove` leaves
    at `index`, moving the indices of the entries after it."""
    container._body[index:index + 1] = entries
    more = len(entries) - 1
    if not more:
        return
    for key, at in list(container._map.items()):
        if isinstance(at, tuple):
            container._map[key] = tuple(i + more if i > index else i for i in at)
        elif at > index:
            container._map[key] = at + more


def _tail(table) -> list:
    """The entries of a table's body from the first comment after its last key on."""
    body = getattr(getattr(table, "value", None), "body", None)
    if not isinstance(body, list):
        return []
    last = max((i for i, (key, _) in enumerate(body) if key is not None), default=-1)
    for i in range(last + 1, len(body)):
        if type(body[i][1]).__name__ == "Comment":
            return list(body[i:])
    return []


def _put_key(table, name: str, value: object) -> None:
    """Set key `name` of a document's table, keeping every other byte: a key the table
    holds keeps its place and trailing comment; a new key goes straight after the table's
    last own key, above any sub-table (or straight under its header when it holds none,
    so it lands above a comment block that follows the table); an inline table is set in
    place."""
    if (name in table or table.as_string().lstrip().startswith("{")
            or not table.value.body):
        table[name] = value
        return
    body = table.value
    keys = [key for key, item in body.body if _own_key(key, item)]
    if keys:
        body._insert_after(keys[-1], name, value)
    else:
        body._insert_at(0, name, value)


def _own_key(key, item) -> bool:
    """Whether a body entry of a table is one of its own keys: a key line, dotted or not,
    and not a `[<table>.<x>]` or `[[<table>.<x>]]` under its own header, which tomlkit
    keeps in the same body. A new key goes after the last own key, so it never lands
    inside such a sub-table."""
    if key is None:
        return False
    return key.is_dotted() or type(item).__name__ not in ("Table", "AoT")


# -- agent roles ----------------------------------------------------------------------

#: Each harness's project-scope agents folder, relative to a project's directory.
PROJECT_AGENTS = {"claude": ".claude/agents", "codex": ".codex/agents"}


def roles(harness: str, *, cwd: str | os.PathLike | None = None,
          env: Mapping[str, str] | None = None) -> frozenset[str]:
    """The agent roles `harness` can start as: the role files in its agents folder (the
    core's harness table, `moxi config moxi harnesses`; its built-in folder when the row
    leaves it empty) and, with `cwd`, in the project's own agents folder. A role is a
    file's name without `.md`, and the `name:` its front matter gives."""
    caller_env = os.environ if env is None else env
    agents_dirs = [_agents_dir(harness, caller_env)]
    if cwd is not None and harness in PROJECT_AGENTS:
        agents_dirs.append(Path(cwd) / PROJECT_AGENTS[harness])
    found: set[str] = set()
    for agents_dir in agents_dirs:
        if agents_dir is None:
            continue
        try:
            files = [p for p in agents_dir.iterdir() if p.suffix in (".md", ".toml")]
        except OSError:
            continue
        for file in files:
            found.add(file.stem)
            name = skills.front_matter_value(file, "name")
            if name:
                found.add(name)
    return frozenset(found)


def _agents_dir(harness: str, env: Mapping[str, str]) -> Path | None:
    try:
        row = place.harnesses(env=env)[0].get(harness)
    except (ConfigError, OSError, KeyError, LookupError):
        return None
    return None if row is None else row.agents


# -- projects -------------------------------------------------------------------------

def projects_api(what: str = "this", available: Callable[[str], bool] | None = None):
    """projects' API module, loaded at the point of use; `NeedsProjects` when projects is
    not installed or does not load."""
    if not _avail(available)("projects"):
        raise NeedsProjects(what)
    found = modules.load("projects", interface=1)
    if not found.ok or found.api is None:
        raise NeedsProjects(what)
    return found.api


def _projects_call(api, call: Callable, *args):
    """Call projects, its errors turned into the launcher's refusals: `NotFound` 3 with
    its hint, `Busy` 75, and `Unreadable` 3 with its reason and fix. A store written by a
    newer projects (`TooNew`) is one the launcher can't read, so it refuses like
    `Unreadable`. projects' `Busy` and `TooNew` are kinds of its `Unreadable`, so `Busy`
    is matched first."""
    busy = getattr(api, "Busy", None)
    not_found = getattr(api, "NotFound", None)
    unreadable = tuple(kind for kind in (getattr(api, "TooNew", None),
                                         getattr(api, "Unreadable", None),
                                         getattr(api, "ProjectsError", None))
                       if isinstance(kind, type))
    try:
        return call(*args)
    except Exception as exc:
        if busy is not None and isinstance(exc, busy):
            raise ProjectsBusy(getattr(exc, "reason", str(exc)), getattr(exc, "fix", None)
                               ) from None
        if not_found is not None and isinstance(exc, not_found):
            raise UnknownProject(getattr(exc, "key", args[0] if args else ""),
                                 getattr(exc, "fix", None)) from None
        if unreadable and isinstance(exc, unreadable):
            raise ProjectsUnreadable(getattr(exc, "reason", str(exc)),
                                     getattr(exc, "fix", None)) from None
        raise


def _get_project(key: str, what: str, available=None):
    api = projects_api(what, available)
    return _projects_call(api, api.get, key)


def _project_for(work_dir: str, available) -> object | None:
    """The project `directory` is in, or None; None without projects."""
    if not available("projects"):
        return None
    try:
        api = projects_api("this", available)
    except NeedsProjects:
        return None
    return _projects_call(api, api.for_path, work_dir)


def dir_place(cwd: str, *, available: Callable[[str], bool] | None = None
                 ) -> tuple[str, str | None]:
    """Where a launch given the folder `cwd` starts: the folder as the command line reads
    it (`~` expanded, a relative path read against this process's directory), and the key
    of the project `resolve` finds that folder in, none without projects or outside every
    project. Raises projects' refusals."""
    cli_dir = catalog.cli_path(cwd)
    _, _, project = _place({"cwd": cli_dir}, cli_dir, _avail(available), "the launch")
    return cli_dir, project.key if project is not None else None


@dataclass(frozen=True)
class Agent:
    """One of a project's agents and the seats whose identity is its name."""

    name: str
    seats: tuple[str, ...]

    def as_json(self) -> dict:
        return {"agent": self.name, "seats": list(self.seats)}


def project_agents(key: str, *, presets: Presets | None = None,
                   env: Mapping[str, str] | None = None,
                   available: Callable[[str], bool] | None = None
                   ) -> tuple[str, list[Agent]]:
    """`moxi launcher presets --project KEY`: the project's key as projects spells it, and
    its agents (the lead first, then the set, names only), each with the seats whose
    `identity` matches its name, or none. A seat's home plays no part."""
    project = _get_project(key, f"--project {key}", available)
    found = presets if presets is not None else read(env=env)
    by_identity: dict[str, list[str]] = {}
    for seat in found.seats.values():
        identity = seat.values.get("identity")
        if isinstance(identity, str) and identity:
            by_identity.setdefault(identity.split("@", 1)[0], []).append(seat.name)
    return project.key, [Agent(name, tuple(sorted(by_identity.get(name, ()))))
                         for name in project.agents]


# -- resolving one launch -------------------------------------------------------------

@dataclass(frozen=True)
class Request:
    """What `resolve` reads of a launch request. Any object with these attributes will
    do (the API's `LaunchRequest` among them); a missing one reads its default here.

    `typed` is the flags typed, as `catalog.parse(...).values` gives them, and `extra`
    the flags passed on (`catalog.parse(...).extra`), which go in as typed
    `extra_flags`. `tail` is the words typed after `--` on the command line
    (`catalog.parse(...).tail`, also in `extra`), which can carry a `go` launch's first
    turn; the page sends none. `left_out` names the catalog rows the launch leaves out, whatever
    `[defaults]` or the preset sets. `cwd` is the caller's directory, the session's when
    nothing names a place; None reads this process's."""

    seat: str | None = None
    project_preset: str | None = None
    typed: Mapping[str, object] = field(default_factory=dict)
    extra: Sequence[str] = ()
    tail: Sequence[str] = ()
    off_posture: bool = False
    #: Whether the launch comes from the launcher page (`api.LaunchRequest.from_page`).
    from_page: bool = False
    #: Whether `moxi launcher`'s own command line asks for it (`api.LaunchRequest.from_cli`).
    from_cli: bool = False
    cwd: str | None = None
    left_out: Sequence[str] = ()
    #: The child presets `--child` turns on, by name.
    children: Sequence[str] = ()
    #: Whether the queue made this launch. A `[defaults]` relaunch is left out of it.
    queued: bool = False
    #: The child mark when this launch is a child session; None otherwise. A
    #: `[defaults]` relaunch is left out of it.
    child: object | None = None


@dataclass(frozen=True)
class Resolved:
    """One launch's values, resolved: what the composers take.

    `values` holds every row offered for this launch, the launcher's then the
    harness's, by name, at its resolved value (a row nothing set holds its shipped
    default). `values["cwd"]` and `values["project"]` hold the resolved directory and
    project key. `sources` says where each value came from: `shipped`, `defaults`,
    `preset`, `typed` or `left-out`; the four place rows (`cwd`, `project`, `scratch`,
    `inbox`) each carry the source of the place the launch starts in, when a layer names one.
    `chosen` names the rows the preset or the typed flags set, which `catalog.fit`
    refuses when the mode can't carry them.

    The launcher's own: `cwd` (absolute; None only for a scratch launch, whose directory
    the launch makes), `project_key` (projects' spelling) and the project's `agents`,
    `identity` and `scope` (None without comms), `posture` (the start posture, "" when
    unset), `target`, and `mode`, the command the composer builds (`interactive` or
    `print` for Claude; `interactive`, `exec` or `host` for Codex). `links` names the
    optional modules the launch goes through (`turns`, `comms`, `projects`, `slots`,
    `notes`, `usage`). `warnings` are one line each, for the caller to print.
    """

    harness: str
    mode: str
    values: Mapping[str, object]
    sources: Mapping[str, str]
    chosen: frozenset[str]
    preset_kind: str | None
    preset_name: str | None
    cwd: str | None
    scratch: bool
    project_key: str | None
    agents: tuple[str, ...]
    identity: str | None
    scope: str | None
    posture: str
    target: str
    off_posture: bool
    links: frozenset[str]
    warnings: tuple[str, ...] = ()
    #: The children on for the launch (`moxi_launcher.children.Child`), in name order.
    children: tuple = ()
    #: The key of the name sequence a filled `identity` was drawn from
    #: (`agent_names.sequence_key`), None when the launch drew no name.
    name_sequence: str | None = None
    #: The launch's settings as they were read once and judged (`catalog.Settings`),
    #: which the composer builds the run file from; None when it gives none.
    settings: catalog.Settings | None = None
    #: Whether the launch runs in a mode where nothing asks by the prompts-off grant
    #: (`prompts_off_refusal`), so turns' ACP host gets `--needs-guards`.
    needs_guards: bool = False
    #: Whether the ACP launch's mode row holds the person's saved `[defaults]` mode where
    #: nothing asks, as a launch a person started takes it (`MODE_FROM_DEFAULTS`). A
    #: replay keeps the mark from its row whoever makes it.
    mode_from_defaults: bool = False
    #: Whether a person started the launch (`seat_names.is_persons_launch`), asked only
    #: where the answer is used: an ACP launch of a harness in
    #: `compose.acp.ACP_MODE_VALUES` with a saved mode where nothing asks, or a replay of
    #: a row with the mark. With `mode_from_defaults` the host takes the mode unchosen.
    persons_launch: bool = False
    #: What the launch's project leaves out (`start_text.ProjectOff`), read when the launch
    #: was resolved; None where nothing read it, and the composer reads it then.
    project_off: object = None

    def values_json(self) -> dict:
        """The values the launch row records: every resolved value, with `mode` and
        `off_posture`, `needs_guards` when the grant let it run, `mode_from_defaults`
        with its mark, and `children` when a child is on. The composer adds what
        `catalog.fit` leaves out."""
        out = {**self.values, "mode": self.mode, "off_posture": self.off_posture}
        if self.needs_guards:
            out["needs_guards"] = True
        if self.mode_from_defaults:
            out[MODE_FROM_DEFAULTS] = True
        if self.children:
            out["children"] = [c.as_json() for c in self.children]
        return out


def harness_of(request, *, presets: Presets | None = None,
               env: Mapping[str, str] | None = None) -> str:
    """The harness a request launches before its flags are parsed: the preset's, else
    the one `[defaults]` names, else the shipped default. A caller parses the typed flags
    against it unless `--harness` was typed (`catalog.typed_harness`). A request that
    leaves `harness` out is refused when it is laid (`layered`)."""
    found = presets if presets is not None else read(env=env)
    preset = _named(request, found)
    if preset is not None and preset.harness in catalog.HARNESSES:
        return str(preset.harness)
    if found.defaults.get("harness") in catalog.HARNESSES:
        return str(found.defaults["harness"])
    return str(catalog.launcher()["harness"].default)


def target_of(request, *, presets: Presets | None = None,
              env: Mapping[str, str] | None = None) -> object:
    """The target a request's layers launch on, its typed flags aside: the preset's,
    else the one `[defaults]` names, else the shipped one, a `target` the request
    leaves out taken out of the layers first. A caller with a target of its own lays the
    rows for that one (`layered`'s `target`). A preset that can't be named reads as
    none here: `layered` refuses it."""
    found = presets if presets is not None else read(env=env)
    try:
        preset = _named(request, found)
    except Refused:
        preset = None
    if "target" in (getattr(request, "left_out", None) or ()):
        return catalog.launcher()["target"].default
    return _bare_target(preset.values if preset is not None else {}, found.defaults)


@dataclass(frozen=True)
class Layered:
    """One launch's rows as the layers lay them, before the place is looked up or any
    rule between rows is checked: what `resolve` builds on, and what a form filled from a
    preset shows.

    `harness` is the harness laid for. `values` holds every row offered for it at its
    layered value, after the place rule and the one-spelling rule: a place row or a
    spelling that another layer's place or spelling replaced holds its shipped default,
    as a left-out row does. `sources` says where each value came from: `shipped`,
    `defaults`, `preset`, `typed` or `left-out`. `place` is the one place named, whole,
    as the latest layer that names one writes it (`place_source`); empty, with `shipped`,
    when none does. A seat's `home` can be that place, though it is no row. `chosen`
    names the rows the preset or the typed flags set. `preset` is the preset named, its
    left-out rows taken out. `defaults` is `[defaults]` as checked, left-out rows kept,
    which the posture rule reads. `warnings` are the preset's, one line each."""

    harness: str
    preset: Preset | None
    values: Mapping[str, object]
    sources: Mapping[str, str]
    chosen: frozenset[str]
    place: Mapping[str, object]
    place_source: str
    defaults: Mapping[str, object]
    warnings: tuple[str, ...] = ()


def layered(request, *, harness: str | None = None, target: object = None,
            presets: Presets | None = None,
            env: Mapping[str, str] | None = None,
            available: Callable[[str], bool] | None = None,
            some_target: bool = False) -> Layered:
    """Lay one launch's rows: the catalog's shipped default, then `[defaults]`, then the
    one preset named, then the flags typed, each later one winning; then the one-spelling
    rule and the place rule. A row the request leaves out (`left_out`) is taken out of
    `[defaults]` and the preset before they are laid, and before the preset is checked
    against the harness, so it holds its shipped default, is not chosen, and neither rule
    sees it. `harness`, when given, is the harness laid for in place of the one the
    layers name; the `harness` row still holds the layers' value.

    The rows laid are those offered on the launch's target, settled from the layers
    before the rows are laid, as the harness is: typed, else the preset's, else
    `[defaults]`', else the shipped one. A typed row, or one the preset sets, that this
    target doesn't take is refused here, though the flags' parser took it for another
    target. An unavailable `comms_tools` is checked and left out, with one warning
    when typed or set by the preset. `target`, when given, is the target laid for in
    place of the one the layers name; the `target` row still holds the layers' value.
    With `some_target`, for a
    reader that launches nothing, the rows laid are those some launch target of the
    harness takes (`catalog.offered_somewhere`), and the preset is checked as `check`
    checks it.

    Raises `UnknownPreset`, `BadPreset`, the catalog's `NeedsModule` for a typed row this
    install does not offer, and its `BadValue`: a left-out name that is no catalog row of
    any harness, a left-out `harness`, a row both typed and left out, a harness no catalog has, two places or
    two spellings of one text in one layer. A `moxi.config.ConfigError` when the file
    can't be read."""
    avail = _avail(available)
    found = presets if presets is not None else read(env=env)
    preset = _named(request, found)
    typed = dict(getattr(request, "typed", None) or {})
    extra = list(getattr(request, "extra", None) or ())
    if extra:
        typed[catalog.EXTRA] = extra
    left_out = _left_out([n for n in getattr(request, "left_out", None) or ()
                          if not n.startswith(CHILD_PREFIX)], typed)

    defaults, problems = _check_defaults(found.defaults, avail, launching=True)
    errors = [p for p in problems if p.level == ERROR and p.code != "needs-module"]
    if errors:
        raise BadPreset(errors[0])
    retired = [p for p in problems if p.code in LEFT_OUT_CODES and p.key not in left_out]
    from_defaults = {k: v for k, v in defaults.items() if k not in left_out}
    if preset is not None and left_out:
        preset = Preset(preset.kind, preset.name, MappingProxyType(
            {k: v for k, v in preset.values.items() if k not in left_out}),
            preset.children)

    shipped_harness = catalog.launcher()["harness"].default
    if harness is None:
        harness = typed.get("harness") or (preset.harness if preset is not None
                                           else None) \
            or from_defaults.get("harness") or shipped_harness
    if harness not in catalog.HARNESSES:
        raise BadValue("harness", f"harness cannot be {harness!r}",
                       "set it to one of " + ", ".join(map(repr, catalog.HARNESSES)))
    if target is None and not some_target:
        target = _bare_target({**(preset.values if preset is not None else {}), **typed},
                              from_defaults)
    contextual_left_out = _contextual_default_problem(from_defaults, harness)
    if contextual_left_out is not None:
        from_defaults.pop(contextual_left_out.key, None)
    if not catalog.passes_on(harness):
        # `[defaults]` serves every harness: one that passes nothing on leaves its
        # `extra_flags` out, and the others still take it.
        from_defaults.pop(catalog.EXTRA, None)

    chosen_preset: dict = {}
    warnings: list[str] = [defaults_left_out_words(p) for p in retired]
    if contextual_left_out is not None:
        warnings.append(f"{contextual_left_out.key} is left out: "
                        f"{contextual_left_out.problem}; {contextual_left_out.hint}")
    if preset is not None:
        chosen_preset, problems = _check_preset(preset, defaults.get("harness")
                                                or shipped_harness, avail, harness=harness,
                                                launching=not some_target, target=target)
        errors = [p for p in problems if p.level == ERROR]
        if errors:
            raise BadPreset(errors[0])
        warnings += [f"{p.where}: {p.problem}" for p in problems if p.level == WARNING
                     and p.key != "identity"]

    rows = (catalog.offered_somewhere(harness, avail) if some_target
            else catalog.offered(harness, avail, target))
    if catalog.COMMS_TOOLS in typed:
        catalog.launcher()[catalog.COMMS_TOOLS].check(typed[catalog.COMMS_TOOLS])
    if (catalog.COMMS_TOOLS not in rows
            and (catalog.COMMS_TOOLS in typed or catalog.COMMS_TOOLS in chosen_preset)):
        warnings.append("comms_tools is ignored: comms is not available for this launch")
    for key, value in typed.items():
        row = catalog.row(harness, key)
        if row is not None and (row.retired is not None or (
                isinstance(value, str) and value in row.retired_values)):
            row.check(value)  # raises `catalog.Retired`, with what to do instead
        if key not in rows and key != catalog.COMMS_TOOLS:
            if row is not None and row.settable:
                why = (row.untaken(avail, harness) if some_target
                       else row.unoffered(avail, harness, target))
                raise NeedsModule(row, *(why or ()))
            raise BadValue(key, f"{key} is not a {harness} row or a launcher row",
                           f"moxi launcher catalog {harness} lists them")

    layers = ((DEFAULTS, from_defaults), (PRESET, chosen_preset), (TYPED, typed))
    values: dict = {}
    sources: dict = {}
    for name, row in rows.items():
        values[name], sources[name] = _fresh(row.default), SHIPPED
        for source, layer in layers:
            if name in layer:
                values[name], sources[name] = _unset_as_default(row, layer[name]), source
        if name in left_out or (sources[name] == SHIPPED and (
                any(p.key == name for p in retired)
                or contextual_left_out is not None
                and contextual_left_out.key == name)):
            sources[name] = LEFT_OUT
    _one_spelling(layers, rows, values, sources)

    # Where the session starts: taken whole from the latest layer that names a place.
    place_source, place = SHIPPED, {}
    for source, layer in layers:
        named = {k: layer[k] for k in PLACE if catalog.is_set(layer.get(k))
                 and (k != HOME or source == PRESET)}
        if named:
            place_source, place = source, named
    if len(place) > 1:
        raise BadValue(next(iter(place)), f"{' and '.join(place)} each name where the "
                       "session starts", "give one of them")
    for name in PLACE:
        if name in rows and name not in place and sources[name] != LEFT_OUT:
            values[name], sources[name] = _fresh(rows[name].default), SHIPPED

    return Layered(
        harness=harness, preset=preset, values=MappingProxyType(values),
        sources=MappingProxyType(sources),
        chosen=frozenset(k for k in (*chosen_preset, *typed) if k in rows),
        place=MappingProxyType(place), place_source=place_source,
        defaults=MappingProxyType(defaults), warnings=tuple(warnings))


#: The code of a retired row or value.
RETIRED = catalog.Retired.code
#: The codes of a `[defaults]` value each launch leaves out with a warning: a retired
#: row or value, and a `warn_at` that names no mark.
LEFT_OUT_CODES = (RETIRED, catalog.WarnMark.code)


def left_out_words(problem: str, hint: str) -> str:
    """The warning of a retired row, value or setting left out of a launch: `problem`
    (`<what> is retired`) as `<what> is left out: <hint>`."""
    what = problem.removesuffix(" is retired")
    return f"{what} is left out: {hint}"


def defaults_left_out_words(problem: Problem) -> str:
    """The warning of a `[defaults]` value each launch leaves out (a problem with a code
    in `LEFT_OUT_CODES`): a retired one's `left_out_words`, and for a `warn_at` that
    names no mark `warn_at is left out: <problem>; <hint>`."""
    if problem.code == catalog.WarnMark.code:
        return f"{problem.key} is left out: {problem.problem}; {problem.hint}"
    return left_out_words(problem.problem, problem.hint)


def _left_out(names: Sequence[str], typed: Mapping[str, object]) -> frozenset[str]:
    """The rows a request leaves out, each a catalog row of some harness, not `harness`
    (a launch needs one), and not typed too; else the catalog's `BadValue` naming the
    first that is not."""
    for name in names:
        if name == "harness":
            raise BadValue(name, "harness can't be left out: a launch needs one",
                           "give the harness to launch, or leave it to the preset")
        if name not in catalog.launcher() and not any(
                name in catalog.load(h) for h in catalog.HARNESSES):
            raise BadValue(name, f"{name} is not a launcher row or a row of any harness, "
                                 "so it can't be left out",
                           "moxi launcher catalog lists the rows")
        if name in typed:
            raise BadValue(name, f"{name} is both given and left out",
                           f"give {name} or leave it out, not both")
    return frozenset(names)


def resolve(request, *, presets: Presets | None = None,
            env: Mapping[str, str] | None = None,
            available: Callable[[str], bool] | None = None,
            draw_name: bool = True, read_only_log: bool = False) -> Resolved:
    """Resolve one launch's values: shipped defaults, then `[defaults]`, then the one
    preset named, then the flags typed (`layered`), each row the request leaves out
    holding its shipped default, except that a seat or Codex launch that sets no
    `warn_at` holds none (`_no_default_mark`). A `recycle_at_limit = relaunch` from
    `[defaults]` is left out (`off`, source `left-out`) when the session can't recycle
    itself (`selfrecycle.missing`), with one line (`RELAUNCH_LEFT_OUT`); typed or set by
    the preset, it is kept and warned of, and a scratch pair is refused
    (`catalog.ScratchRecycle`). A queue run or a child session leaves that default out
    and says nothing, in a slot too. A queued request's `sequence_identity` is the name it
    already drew from its project preset's sequence; resolution uses that name without
    drawing another. With `draw_name` False, resolution draws none: a probe that reads a
    launch's rows (its place, its account or its compared rows) leaves the one draw to
    the launch itself, and still records the sequence's key. It resolves as that launch
    will all the same: with no `sequence_identity` it fills no name, but every decision
    that turns on a comms name (the mode, the posture brief, the headless rows, the
    children's parent name, the links) sees one (`_STAND_IN`). With `read_only_log`,
    the sequence's name lookup reads the launch log without migrating it.
    Then `_settle_recycle`, and `_settle_stop`: a `stop_at` on a launch that can't
    relaunch itself is refused, or left out when it came from `[defaults]` (a queue run
    or a child session says nothing about that), unless it is a queued run's own stop
    (the request's `queue_stop`). Once the mode is known,
    `_settle_handoff_prompt`: a `handoff_before_expiry` the launch can't use is left
    out, with a line or, from `[defaults]` on a queue run or a child session, with
    nothing said; then
    `_settle_cache_rows`: a cache-timer row from `[defaults]` that the
    composer would refuse here is left out with a warning. Over ACP, a saved
    `[defaults]` mode where nothing asks, for a harness whose mode row takes fewer values
    there (`compose.acp.ACP_MODE_VALUES`), is the launch's mode and effective default
    where a person started the launch (`seat_names.is_persons_launch`, asked only then),
    marked `mode_from_defaults`; elsewhere it is left out (`_settle_acp_mode`). Either
    way the launch says so in one line. Reads
    projects when a place needs it. Raises a
    `catalog.Refused`: `UnknownPreset`, `BadPreset`, `OffPosture`, `PostureBrief`,
    `NotYet`, `NeedsProjects`, `UnknownProject`, `ProjectsUnreadable`, `ProjectsBusy`, or the
    catalog's `BadValue` or `StopMark`; a `moxi.config.ConfigError` when the file can't be
    read."""
    avail = _avail(available)
    laid = layered(request, presets=presets, env=env, available=avail)
    preset, harness, place = laid.preset, laid.harness, laid.place
    values, sources, chosen = dict(laid.values), dict(laid.sources), laid.chosen
    off_posture = bool(getattr(request, "off_posture", False))
    warnings = list(laid.warnings) + _settings_left_out()

    caller = getattr(request, "cwd", None) or os.getcwd()
    cwd, scratch, project = _place(place, caller, avail,
                                   preset.where if preset is not None else "the launch")
    if place:
        for name in PLACE_ROWS:
            sources[name] = laid.place_source
    values["cwd"] = cwd or ""
    values["scratch"] = scratch
    values["project"] = project.key if project is not None else ""
    if scratch and values.get("notes_dir"):
        _scratch_notes_dir(values, sources)
    if _no_default_mark(harness, preset, scratch=scratch, source=sources.get(WARN_AT)):
        values[WARN_AT] = ""
    quiet = _quiet_default(request)
    warnings += _settle_recycle(harness, values, sources, cwd=cwd, available=avail,
                                quiet=quiet)
    warnings += _settle_stop(harness, values, sources, cwd=cwd, available=avail,
                             quiet=quiet,
                             queue_stop=bool(getattr(request, "queue_stop", None)))
    persons = _persons_acp(request, harness, values, laid.defaults, env)
    warnings += _settle_acp_mode(harness, values, sources, off_posture=off_posture,
                                 persons=persons)
    mode_from_defaults = persons and _is_saved_mode(harness, values, laid.defaults)
    if mode_from_defaults:
        from .compose.acp import SAVED_APPLIED

        warnings.append(_saved_line(harness, values, SAVED_APPLIED))

    given = _launch_settings(harness, values, request, cwd)
    needs_guards = _check_posture_rows(
        harness, values, sources, laid.defaults, off_posture, given=given,
        from_page=bool(getattr(request, "from_page", False)), env=env, persons=persons)
    catalog.refuse_values(harness, values, chosen=chosen, available=avail)

    posture = values.get("posture") or ""
    if posture:
        problem = _posture_problem("the launch", posture, avail)
        if problem is not None:
            raise BadPreset(problem)

    identity = values.get("identity") or None
    scope = values.get("scope") or None
    target = str(values.get("target") or "terminal")
    # An ACP launch is refused its name without comms (`mode_of`), never run without it.
    if identity and not avail("comms") and target != "acp":
        warnings.append(f"identity {identity} is ignored: comms is not installed")
        identity = scope = None
        values["identity"], values["scope"] = "", ""

    mode, turns, more, name_sequence, stand_in = _settle_identity_and_mode(
        harness, target, identity, preset=preset, project=project, values=values,
        sources=sources, warnings=warnings, env=env, available=avail,
        sequence_identity=getattr(request, "sequence_identity", None),
        draw_name=draw_name, read_only_log=read_only_log)
    warnings += more
    identity = values.get("identity") or None
    # The name every decision below sees; the stand-in is never recorded or launched.
    named = identity or (_STAND_IN if stand_in else None)

    if posture:
        _check_posture_brief(posture, values)

    if named is None:
        # Only comms' wrapper takes these, and it runs only for a launch with an identity.
        for name in ("director", "scope", catalog.STEERED_BY, catalog.COMMS_TOOLS):
            if name in chosen and catalog.is_set(values.get(name)):
                warnings.append(f"{name} is ignored: the launch has no identity, and only "
                                "comms' wrapper takes it")

    _headless_rows(harness, target, named, values, chosen, warnings)
    warnings += _settle_handoff_prompt(
        harness, target, values, sources, cwd=cwd, quiet=quiet,
        own_name=named or (preset.name if preset is not None and preset.kind == "seat"
                           else None))
    warnings += _settle_cache_rows(harness, mode, target, values, sources)
    catalog.refuse_wrapper_flags(harness, named, values.get(catalog.EXTRA) or ())

    from . import tool_limit

    tool_limit.refuse(harness, values,
                      typed=frozenset(n for n, s in sources.items() if s == TYPED), env=env)
    kids = _children_on(request, found=presets, preset=preset, harness=harness,
                        identity=named, available=avail, env=env)
    warnings += [f"child.{kid.preset}: {warning}" for kid in kids
                 for warning in children.warnings(kid)]
    links = {name for name, on in (
        ("turns", turns), ("comms", named is not None or posture.startswith(WITH)),
        ("projects", project is not None), ("slots", target == "slot"),
        ("notes", catalog.is_set(values.get("notes_dir")) or catalog.is_set(values.get(INBOX))),
        ("usage", catalog.is_set(values.get(WARN_AT)))) if on}
    return Resolved(
        harness=harness, mode=mode, values=MappingProxyType(values),
        sources=MappingProxyType(sources), chosen=chosen,
        preset_kind=preset.kind if preset is not None else None,
        preset_name=preset.name if preset is not None else None,
        cwd=cwd, scratch=scratch, project_key=project.key if project is not None else None,
        agents=tuple(project.agents) if project is not None else (),
        identity=identity, scope=scope, posture=str(posture), target=target,
        off_posture=off_posture, links=frozenset(links), warnings=tuple(warnings),
        children=tuple(kids), name_sequence=name_sequence, settings=given,
        needs_guards=needs_guards, mode_from_defaults=mode_from_defaults,
        persons_launch=persons, project_off=start_text.project_off(
            project.key if project is not None else None))


def _launch_settings(harness: str, values: Mapping[str, object], request,
                     cwd: str | None) -> catalog.Settings | None:
    """The settings a launch of `values` gives, read once from the launch's working
    folder `cwd` (a scratch launch's is the one its name makes) and judged
    (`catalog.read_settings`); None for a harness whose settings the launcher does not
    judge by what they hold."""
    if harness not in catalog.POSTURE_SETTINGS:
        return None
    if cwd is None:
        from .compose.common import scratch_dir

        cwd = str(scratch_dir(str(values.get("name") or "")))
    extra = [*(values.get(catalog.EXTRA) or ()),  # type: ignore[misc]
             *(getattr(request, "append_flags", None) or ())]
    return catalog.read_settings(harness, {**values, catalog.EXTRA: extra}, cwd=cwd)


def _children_on(request, *, found: Presets | None, preset: Preset | None, harness: str,
                 identity: str | None, available, env) -> list:
    """The children a launch turns on, resolved and checked
    (`moxi_launcher.children.resolve_on`): `[defaults.child.*]`, the preset's nested
    tables, and `--child`, less `--leave-out child.NAME`."""
    from . import children

    found = found if found is not None else read(env=env)
    typed = tuple(getattr(request, "children", None) or ())
    nested_preset = dict(preset.children) if preset is not None else {}
    if not (found.default_children or nested_preset or typed):
        return []
    cat = children.Catalogue.of(found.children)
    return children.resolve_on(
        cat, harness=harness, defaults=found.default_children, preset=nested_preset,
        typed=typed, left_out=tuple(getattr(request, "left_out", None) or ()),
        available=available, conditions=lambda name: catalog.CONDITIONS[name](harness) is None,
        has_parent_name=bool(identity))


def _settle_identity_and_mode(
        harness: str, target: str, identity: str | None, *, preset: Preset | None,
        project: object | None, values: dict, sources: dict, warnings: list[str],
        env: Mapping[str, str] | None, available: Callable[[str], bool],
        sequence_identity: str | None = None,
        draw_name: bool = True,
        read_only_log: bool = False,
) -> tuple[str, bool, list[str], str | None, bool]:
    """Fill a comms name for a fresh project preset launch that sets none: the request's
    already-drawn `sequence_identity`, else the next free name, checked in the scope the
    launch binds it in; then compute `mode_of`. With it, return the key of the sequence
    the name was drawn from (`agent_names.sequence_key`), or None when no name was filled.
    With `draw_name` False and no `sequence_identity` no name is drawn or filled: the
    mode is computed, and the key returned, as for the name the launch will draw, and
    the last value, True only then, tells the caller to decide as for a named launch.
    A launch whose harness takes no name on its target (`catalog.names_by`) gets none.
    When `mode_of` refuses a launch under that sequence name
    (Codex without comms' Codex wrapper or turns' host; headless for a harness comms'
    headless wrapper doesn't take), no name is filled and a warning says why."""
    from . import agent_names

    if (identity is None and catalog.names_by(harness, target) != "none" and preset is not None
            and agent_names.has_sequence(preset)
            and sources.get("identity") != LEFT_OUT and available("comms")):
        scope = str(values.get("scope") or "") or None
        # The names follow the preset, not the launch's place: the project its `project`
        # row names (read again when the place is elsewhere), else its own name, so a
        # folder picked for one launch names it as the preset's own place would.
        key = str(preset.values.get("project") or "")
        own = (project if project is not None
               and str(getattr(project, "key", "")).casefold() == key.casefold() else None)
        if key and own is None:
            own = agent_names.named_project(preset, available)
        candidate = sequence_identity
        if candidate is None and draw_name:
            candidate, _ = agent_names.next_name(preset, project=own, env=env,
                                                 available=available, scope=scope,
                                                 read_only_log=read_only_log)
        if candidate is not None or not draw_name:
            try:
                mode, turns, more = mode_of(harness, target, identity=candidate or _STAND_IN,
                                            available=available)
            except NotYet as exc:
                said = candidate or "drawn at launch"
                warnings.append(f"agent name {said} is not filled: {exc.problem}")
                return (*mode_of(harness, target, identity=None, available=available),
                        None, False)
            key = agent_names.sequence_key(preset, own)
            if candidate is None:
                return mode, turns, more, key, True
            values["identity"] = candidate
            sources["identity"] = FILLED
            return mode, turns, more, key, False
    return (*mode_of(harness, target, identity=identity, available=available), None, False)


#: The comms name a probe (`resolve` with `draw_name` False) decides under in place of
#: the one its launch will draw. Only ever passed to the checks that ask whether a launch
#: holds a name; never filled, recorded, declared, shown or launched.
_STAND_IN = "<drawn at launch>"


def _settings_left_out() -> list[str]:
    """The warning of each retired key the launcher's config file still sets, which its
    reader leaves out (`moxi.config`'s `left_out`); none when the file can't be read,
    which every launcher read of its settings reports itself."""
    from . import settings

    try:
        left = settings.current().left_out
    except ConfigError:
        return []
    return [f"{name} is left out: {words}" for name, words in left.items()]


#: The row that recycles a launch at its context limit.
RECYCLE_AT_LIMIT = "recycle_at_limit"
#: The line of a `[defaults]` relaunch left out of a launch that can't recycle itself.
#: `{problem}` is the item `selfrecycle.missing` names.
RELAUNCH_LEFT_OUT = ("recycle_at_limit relaunch, your default, is left out: this launch "
                     "{problem}")
#: The one warning at `[defaults]` where no launch on this machine can relaunch itself.
RELAUNCH_NOWHERE = ("recycle_at_limit relaunch is left out of every launch: slots does "
                    "not run here")
RELAUNCH_NOWHERE_HINT = "relaunch runs where slots run"

#: The warning of a launch set to relaunch itself by a flag, the page or its preset
#: whose session can't (`selfrecycle.missing`): what it fails, and what would let it.
RELAUNCH_NOT_APPLIED = ("recycle_at_limit relaunch does nothing on this launch: it "
                        "{problem}; {hint}")


def _quiet_default(request) -> bool:
    """Whether a `[defaults]` relaunch is left out of this launch with nothing said: the
    queue made it, or it is a child session. Something else ends a queue run or carries
    a child on, so the default is no part of either even where the session could use it."""
    return (bool(getattr(request, "queued", False))
            or getattr(request, "child", None) is not None)


def _settle_recycle(harness: str, values: dict, sources: dict, *, cwd: str | None,
                    available: Callable[[str], bool], quiet: bool = False) -> list[str]:
    """Settle `recycle_at_limit = relaunch` before the values are checked, and return
    the warnings. `recycle_at_limit` ships `off`, so a relaunch here was set by a flag,
    the page, the preset or `[defaults]`. One from `[defaults]` whose session can't
    recycle itself (`selfrecycle.missing`) is left out: the launch holds `off`, source
    `left-out`, and says so in one line (`RELAUNCH_LEFT_OUT`). A queue run or a child
    session (`quiet`) leaves that default out even where the session could recycle
    itself, and says nothing. A relaunch typed, set on the page or by the preset is
    kept, and warned of with the item it fails (`RELAUNCH_NOT_APPLIED`), so a value set
    for the launch is never silently without effect; `catalog.refuse_values` then
    refuses the pairs it refuses. A relaunch with no warn-at mark is armed and never
    told, and says nothing: that is what was set."""
    from . import selfrecycle

    if values.get(RECYCLE_AT_LIMIT) != "relaunch":
        return []
    source = sources.get(RECYCLE_AT_LIMIT)
    target = values.get("target")
    found = selfrecycle.missing(
        harness=harness, target=str(target or ""), in_slot=target == "slot", cwd=cwd,
        values=values, source=source,
        slots_here=lambda: available(slots.MODULE) and catalog.slots_here())
    if source == DEFAULTS and (quiet or found is not None):
        values[RECYCLE_AT_LIMIT], sources[RECYCLE_AT_LIMIT] = "off", LEFT_OUT
        if quiet or found is None:
            return []
        return [RELAUNCH_LEFT_OUT.format(problem=found.problem)]
    if found is not None:
        return [RELAUNCH_NOT_APPLIED.format(problem=found.problem, hint=found.hint)]
    return []


def apply_fork_defaults(harness: str, values: dict, *, cwd: str | None, target: str,
                        warn_at: str | None, env: Mapping[str, str] | None) -> list[str]:
    """Apply the two lifecycle defaults a fork made by hand takes, and say what it
    leaves out. A warning mark given to the fork wins."""
    offered = catalog.offered(harness, slots.links, target)
    names = (WARN_AT, RECYCLE_AT_LIMIT) if warn_at is None else (RECYCLE_AT_LIMIT,)
    defaults = {name: value for name, value in read(env=env).defaults.items()
                if name in names and name in offered}
    taken, problems = _check_defaults(defaults, slots.links, launching=True)
    for problem in problems:
        if problem.level == ERROR:
            raise BadPreset(problem)
    warnings = [defaults_left_out_words(problem) for problem in problems]
    values.update(taken)
    sources = dict.fromkeys(taken, DEFAULTS)
    warnings += _settle_recycle(harness, values, sources, cwd=cwd, available=slots.links)
    return warnings


#: The row holding the mark past which a session may only wrap up.
STOP_AT = "stop_at"
#: The warning of a `stop_at` from `[defaults]` on a launch that can't relaunch itself.
STOP_AT_LEFT_OUT = ("stop_at is left out: a stop needs a launch that can relaunch "
                    "itself, and this launch {problem}")
#: A `stop_at` chosen for a launch that can't relaunch itself: the problem, then the hint.
STOP_NO_WAY_OUT = ("stop_at needs a launch that can relaunch itself, its one way out, and "
                   "this launch {problem}")


def _settle_stop(harness: str, values: dict, sources: dict, *, cwd: str | None,
                 available: Callable[[str], bool], quiet: bool = False,
                 queue_stop: bool = False) -> list[str]:
    """Settle `stop_at` before the values are checked, and return the warnings. A stop
    leaves a session only wrap-up, the self relaunch last, so it is taken only where the
    session can relaunch itself (`selfrecycle.missing`, armed). Chosen for the launch (a
    flag, the page or its preset), a `stop_at` is checked by `catalog.refuse_stop_mark`
    first, then refused (`catalog.StopMark`) where the launch can't relaunch itself. One
    from `[defaults]`, which serves every launch, is left out of such a launch, with a
    warning; a queue run or a child session (`quiet`) says nothing about that leave-out.
    `catalog.refuse_values` checks the rest. A queued run's stop (`queue_stop`,
    the request's `queue_stop` set) leaves by the queue's next run, so only
    `catalog.refuse_stop_mark` checks it."""
    from . import selfrecycle

    if not catalog.is_set(values.get(STOP_AT)):
        return []
    from_defaults = sources.get(STOP_AT) == DEFAULTS
    if not from_defaults or queue_stop:
        catalog.refuse_stop_mark(values)
    if queue_stop:
        return []
    target = values.get("target")
    found = selfrecycle.missing(
        harness=harness, target=str(target or ""), in_slot=target == "slot", cwd=cwd,
        values=values, source=sources.get(RECYCLE_AT_LIMIT),
        slots_here=lambda: available(slots.MODULE) and catalog.slots_here())
    if found is None:
        return []
    if from_defaults:
        values[STOP_AT], sources[STOP_AT] = "", LEFT_OUT
        if quiet:
            return []
        return [STOP_AT_LEFT_OUT.format(problem=found.problem)]
    raise catalog.StopMark(STOP_AT, STOP_NO_WAY_OUT.format(problem=found.problem),
                           found.hint)


#: The row holding the context mark usage warns at.
WARN_AT = "warn_at"


def _no_default_mark(harness: str, preset, *, scratch: bool, source: str | None) -> bool:
    """Whether the launch drops `warn_at`'s shipped default: a seat launch outside a
    scratch folder, or a Codex launch, warns only at a mark it sets (in `[defaults]`, its
    preset or a flag). One-off, project and scratch launches keep the default."""
    if source not in (SHIPPED, LEFT_OUT):
        return False
    seat = preset is not None and preset.kind == "seat" and not scratch
    return seat or harness == "codex"


#: The row holding a headless launch's exit rule; each value is one `--exit` of comms'
#: wrapper, and none leaves comms' own default rule.
HEADLESS_EXIT = "headless_exit"
#: The cache-timer rows a headless launch with an identity leaves out: a recycle asks the
#: session for a clear or compact. `keep_warm` stays: a nudge is a turn, which starts the
#: exit rule's idle count again, so the session ends by its rule once keep-warm stops
#: nudging (nothing at work, or a cap spent).
CACHE_TIMER_ROWS = ("recycle_on_expiry",)
#: The warning of an exit rule under which mail held for a cold cache can outlast the
#: session: it has idle= or after= and no cold.
COLD_GAP = ("headless_exit has idle= or after= and no cold: mail sent once the session's "
            "cache is cold waits for the name's next holder; add cold to end the session "
            "then")


def _headless_rows(harness: str, target: str, identity: str | None, values: dict,
                   chosen: frozenset[str], warnings: list[str]) -> None:
    """Settle the rows that depend on a headless launch holding a comms name.

    On any other launch `headless_exit` goes back to its default, with a warning when the
    launch chose it. On such a launch the cache-timer rows (`CACHE_TIMER_ROWS`) set to
    anything but `off` go back to `off` with a warning, and the exit rule is checked with
    comms' own parser (`parse_exit` in its API), so a value comms' wrapper would refuse is
    refused here, before the detached start, in comms' words (`BadValue`). A rule with
    `idle=` or `after=` and no `cold` adds the `COLD_GAP` warning."""
    rule = values.get(HEADLESS_EXIT)
    if not (identity and target == "headless"):
        if catalog.is_set(rule):
            if HEADLESS_EXIT in chosen:
                warnings.append(f"{HEADLESS_EXIT} is ignored: only a headless launch with an "
                                "identity runs under comms' headless wrapper, which takes it")
            values[HEADLESS_EXIT] = []
        return
    for name in CACHE_TIMER_ROWS:
        value = values.get(name)
        if name in values and value not in (None, "", "off"):
            warnings.append(f"{name} {value} is left out: a headless session with an "
                            "identity ends by its exit rule, which the cache timer would "
                            "work against")
            values[name] = "off"
    if not catalog.is_set(rule):
        return
    parse = getattr(comms_api(), "parse_exit", None)
    if parse is None:
        return
    try:
        parsed = parse([str(value) for value in rule], harness=harness)
    except ValueError as exc:
        raise BadValue(HEADLESS_EXIT, f"comms refuses {HEADLESS_EXIT} "
                                      f"{_show(list(rule))}: {exc}",
                       "give done, cold, idle=<D> or after=<D>, each once, D like 90m "
                       "or 2h") from None
    if getattr(parsed, "cold_gap", False):
        warnings.append(COLD_GAP)


#: The line of a `handoff_before_expiry` left out of a launch that can't use it:
#: `{why}` is one of the `HANDOFF_PROMPT_NO_*` reasons.
HANDOFF_PROMPT_LEFT_OUT = "handoff_before_expiry on is left out: {why}"
HANDOFF_PROMPT_NO_DIR = "this launch has no handoff folder"
HANDOFF_PROMPT_NO_NAME = "this launch has no name of its own"
HANDOFF_PROMPT_ASKS = "this launch asks before it writes a file"
HANDOFF_PROMPT_REFUSES = "this launch refuses a file write no rule allows"
HANDOFF_PROMPT_HEADLESS = ("a headless session ends by its own exit rule, and a headless "
                           "start shows no handoff")
#: The permission modes in which a Claude session writes any file with nobody there, and
#: the one that writes unasked only inside its working folder and the added ones.
_WRITES_UNASKED = ("auto", "bypassPermissions")
_WRITES_IN_REACH = "acceptEdits"
#: The permission mode that refuses what no rule allows, which a tool limit runs in.
_REFUSES_UNALLOWED = "dontAsk"


def _settle_handoff_prompt(harness: str, target: str, values: dict, sources: dict, *,
                           cwd: str | None, own_name: str | None,
                           quiet: bool = False) -> list[str]:
    """Settle `handoff_before_expiry = on` once the launch's target and name are known,
    and return the warnings. The row ships `off`. One from `[defaults]` on a queue run
    or a child session (`quiet`) is left out with nothing said. On any other launch that
    can't use it, the row is left out whoever set it (`off`, source `left-out`), with one
    line (`HANDOFF_PROMPT_LEFT_OUT`) naming the first of these the launch fails
    (`handoff_prompt_problem`): a headless launch of any harness; then, for Claude in a
    terminal or a slot, no handoff folder, no name of its own, and a permission mode
    that can't write the handoff with nobody there. A launch of another harness in a
    window, and an ACP launch, is left for `_settle_cache_rows` and its composer, which
    leave the row out of `[defaults]` and refuse it chosen, as they do `keep_warm`."""
    from .handoff_prompt import ROW

    if values.get(ROW) != "on":
        return []
    if sources.get(ROW) == DEFAULTS and quiet:
        values[ROW], sources[ROW] = "off", LEFT_OUT
        return []
    why = handoff_prompt_problem(harness, target, values, cwd=cwd, own_name=own_name)
    if why is None:
        return []
    values[ROW], sources[ROW] = "off", LEFT_OUT
    return [HANDOFF_PROMPT_LEFT_OUT.format(why=why)]


def handoff_prompt_problem(harness: str, target: str, values: Mapping[str, object], *,
                           cwd: str | None, own_name: str | None) -> str | None:
    """Why a launch leaves `handoff_before_expiry` out (one of the `HANDOFF_PROMPT_*`
    reasons), or None: it takes the row, or its composer decides (another harness in a
    window, any ACP launch). `own_name` is the launch's comms name or its seat's name,
    None for a launch with neither. The launch's own `permission_mode` and tool limit
    alone decide whether it writes unasked: no allow rule, saved rule or later change of
    mode is read."""
    from . import handoffs
    from . import tool_limit

    if target == "headless":
        return HANDOFF_PROMPT_HEADLESS
    if harness != "claude" or target not in ("slot", "terminal"):
        return None
    handoff_dir = None
    if not values.get("scratch"):
        try:
            handoff_dir = handoffs.handoff_dir(
                str(cwd or "."), notes_dir=str(values.get("notes_dir") or "") or None,
                create=False, create_own=False, warn=False)
        except handoffs.NoNotesDir:
            pass
    if handoff_dir is None:
        return HANDOFF_PROMPT_NO_DIR
    if own_name is None or (own_name != _STAND_IN and handoffs.check_key(
            own_name.split("@", 1)[0], warn=False) is None):
        return HANDOFF_PROMPT_NO_NAME
    permission_mode = str(values.get("permission_mode") or "default")
    if tool_limit.is_limited(values) or permission_mode == _REFUSES_UNALLOWED:
        return HANDOFF_PROMPT_REFUSES
    if permission_mode in _WRITES_UNASKED:
        return None
    if permission_mode == _WRITES_IN_REACH and _in_reach(handoff_dir, cwd, values):
        return None
    return HANDOFF_PROMPT_ASKS


def _in_reach(handoff_dir: Path, cwd: str | None, values: Mapping[str, object]) -> bool:
    """Whether `handoff_dir` lies in the launch's working folder `cwd` or in one of its
    `add_dir` folders, a relative one read from `cwd`."""
    if cwd is None:
        return False
    base = Path(cwd)
    wanted = _real(handoff_dir)
    added = values.get("add_dir") or ()
    for one in (base, *(base / str(entry) for entry in added  # type: ignore[union-attr]
                        if str(entry))):
        if wanted.is_relative_to(_real(one)):
            return True
    return False


def _real(path: Path) -> Path:
    """`path` with its links followed where it exists, as given where it can't be read."""
    try:
        return path.resolve()
    except OSError:
        return path


#: The warning of a cache-timer row from `[defaults]` that the launch's composer would
#: refuse: the row, its value, and the composer's problem.
CACHE_ROW_LEFT_OUT = "{row} {value} is left out: {problem}"


def _cache_row_rule(harness: str,
                    mode: str) -> Callable[[str, str, str], tuple[str, str] | None] | None:
    """The composer's rule for where the cache-timer rows can act (`cache_row_problem`),
    for a launch whose composer refuses them by it: an ACP launch's, whatever its harness,
    which takes neither row; a Codex or OpenCode launch's on any other target; None for
    any other."""
    from .compose import acp, codex, opencode

    if mode == acp.MODE:
        return lambda row, _mode, _target: acp.cache_row_problem(row, harness)
    return {"codex": codex.cache_row_problem,
            "opencode": opencode.cache_row_problem}.get(harness)


def _settle_cache_rows(harness: str, mode: str, target: str, values: dict,
                       sources: dict) -> list[str]:
    """Leave out each cache-timer row set in `[defaults]` that the launch's composer
    would refuse (`_cache_row_rule`): it goes back to `off`, with a warning
    (`CACHE_ROW_LEFT_OUT`). `[defaults]` serves every launch, so a value there must not
    stop a windowed one; a value chosen for the launch (a flag, the page or its preset)
    stays, for the composer to refuse."""
    from .compose import common

    rule = _cache_row_rule(harness, mode)
    if rule is None:
        return []
    warnings = []
    for row in common.cache_rows_set(values):
        if sources.get(row) != DEFAULTS:
            continue
        found = rule(row, mode, target)
        if found is None:
            continue
        warnings.append(CACHE_ROW_LEFT_OUT.format(row=row, value=values[row],
                                                  problem=found[0]))
        values[row], sources[row] = "off", LEFT_OUT
    return warnings


def _one_spelling(layers, rows, values: dict, sources: dict) -> None:
    """Each text given inline or from a file (`TWO_SPELLINGS`) is taken from the latest
    layer that gives it either way, so `instructions` typed on the command line
    replaces a seat's `instructions_file`; the other spelling goes back to its default.
    One layer giving both is refused, since one of them would go unread."""
    for inline, from_file in TWO_SPELLINGS:
        for source, layer in reversed(layers):
            given = [k for k in (inline, from_file) if catalog.is_set(layer.get(k))]
            if len(given) == 2:
                raise BadValue(inline, f"both {inline} and {from_file} are given",
                               "give one of them")
            if given:
                other = from_file if given[0] == inline else inline
                if other in rows and sources.get(other) not in (source, LEFT_OUT):
                    values[other], sources[other] = _fresh(rows[other].default), SHIPPED
                break


def mode_of(harness: str, target: str, *, identity: str | None = None,
            available: Callable[[str], bool] | None = None) -> tuple[str, bool, list[str]]:
    """The command a launch composes, whether it goes with turns, and any warning line.

    Claude and Pi: `interactive` in a terminal or slot, `print` headless; a Pi launch
    with an identity runs comms' Pi wrapper. Codex: `host` with
    turns, in a terminal, a slot or headless (with no window); without turns
    `interactive`, or `exec` headless. A Codex launch with turns but without turns' host
    installed, or headless beside a turns too old to say whether its host can start where
    Python has no Unix sockets (`headless_without_sockets`), runs as one without turns,
    with a warning. Where turns gives a reason its host can't start on this system
    (`codex_host_refusal`), a launch in a window is refused (`NotYet`) when turns' codex
    extra is installed, and a headless one is `exec` with the reason as its warning. A
    Codex launch with an identity runs comms' Codex wrapper, which execs
    turns' host, so it is `host` and refused where the host can't start, turns gives such a
    reason, or comms has no such wrapper. A headless launch with an identity runs comms' wrapper with its
    headless flags (Claude in `print` mode, Codex in `host`), and is refused (`NotYet`)
    for a harness comms' `HEADLESS` doesn't name (`comms_headless`). OpenCode: its own
    composer's `mode_of` (`compose.opencode`): `host` with turns when turns'
    OpenCode host can start (with a window in a terminal or a slot, without one
    headless), else `interactive` or `run` with one warning line. An OpenCode launch
    with an identity runs comms' OpenCode wrapper, which execs turns' host, so it is
    `host` and refused where comms offers no such wrapper or the host can't start. A plain harness
    (`catalog.plain`): the mode whose targets hold `target`, never with turns, read first;
    `compose.plain.NoMode` when none does. A harness with no composer of its own and
    not plain raises `ValueError`, as `compose.compose` does. On the `acp` target, a launch
    with an identity runs comms' ACP wrapper, and is refused (`NotYet`) where comms is not
    installed or offers no such wrapper with the host's options (`comms_acp_flags`)."""
    if target == "acp":
        avail = _avail(available)
        if not avail("turns"):
            raise NotYet("target", "the ACP target needs turns, which is not installed",
                         f"install {needed('turns')}, or launch with another target")
        if acp_profile(harness) is None:
            raise NotYet("target", f"turns has no ACP profile for {harness}",
                         "launch with another target, or install a turns version that "
                         f"supports {harness} over ACP")
        if acp_host() is None:
            raise NotYet("target", f"turns' ACP host ({ACP_HOST}) is not installed",
                         f"install {needed('turns')}, or launch with another target")
        if identity and comms_acp_flags(comms_api() if avail("comms") else None) is None:
            raise NotYet("identity", "an ACP launch with a comms name needs comms' ACP "
                         "wrapper (moxi comms acp) with the host's options, which "
                         + ("this comms does not offer" if avail("comms")
                            else "is not installed"),
                         ("upgrade moxi-comms" if avail("comms")
                          else f"install {needed('comms')}") + ", or leave the identity out")
        return "acp", True, []
    if catalog.plain(harness):
        from .compose import plain

        return plain.mode_of(harness, target).name, False, []
    avail = _avail(available)
    turns = avail("turns")
    if harness == "opencode":
        from .compose import opencode

        if identity:
            if target == "headless" and harness not in comms_headless(comms_api()):
                raise NotYet("identity", "a headless OpenCode launch with an identity "
                             "needs comms' headless wrapper flags, which this comms "
                             "does not take yet", "leave the identity out, or launch "
                             "in a terminal or slot")
            if not comms_wrapper(harness):
                raise NotYet("identity", "an OpenCode launch with an identity needs "
                             "comms' OpenCode wrapper (moxi comms opencode), which "
                             "this comms does not offer",
                             f"install {needed('comms')}, or launch without an identity")
            if not turns or not _opencode_host_installed():
                raise NotYet("identity", "an OpenCode launch with an identity runs "
                             "under turns' OpenCode host, which can't start here",
                             "install moxi-turns with its OpenCode host, or launch "
                             "without an identity")
        return opencode.mode_of(target, identity=identity, turns=turns,
                                host_available=_opencode_host_installed())
    headless = target == "headless"
    if identity and headless and harness not in comms_headless(comms_api()):
        raise NotYet("identity", "a headless launch with an identity is not taken yet",
                     "it waits on comms' headless wrapper; launch in a terminal or slot, "
                     "or without an identity")
    if harness == "claude":
        return ("print" if headless else "interactive"), turns, []
    if harness == "pi":
        return ("print" if headless else "interactive"), turns, []
    if harness != "codex":
        if harness in catalog.HARNESSES:
            raise NotYet("harness", f"{harness} runs over ACP only, so it has no "
                         f"{target} launch", "launch with --target acp")
        raise ValueError(f"no composer for harness {harness!r}")
    from .compose import codex

    refusal = codex_host_refusal() if turns else None
    if identity:
        if not comms_codex():
            raise NotYet("identity", "a Codex launch with an identity needs comms' Codex "
                         "wrapper (moxi comms codex), which this comms does not offer",
                         f"install {needed('comms')}, or launch without an identity")
        if refusal is not None:
            raise _refused(codex.refused(refusal, named=True))
        if not turns or not _host_installed():
            raise NotYet("identity", "a Codex launch with an identity runs under turns' "
                         f"Codex host ({CODEX_HOST}), which can't start here",
                         "install moxi-turns with its codex extra, or launch without an "
                         "identity")
        return "host", True, []
    if not turns:
        return ("exec" if headless else "interactive"), False, []
    if refusal is not None and headless:
        return "exec", False, [codex.refused_warning(refusal)]
    if refusal is not None and _codex_extra_installed():
        raise _refused(codex.refused(refusal, named=False))
    if not _host_installed():
        return ("exec" if headless else "interactive"), False, [
            f"turns' Codex host ({CODEX_HOST}) can't start here, as it is not installed "
            "or turns lacks its codex extra: launching codex without turns"
            + (", so no steer reaches its turn" if headless else "")]
    if headless and headless_without_sockets():
        return "exec", False, [
            f"turns' Codex host ({CODEX_HOST}) can't run a headless launch here, as this "
            "system has no Unix sockets for it: launching codex exec without turns, so no "
            "steer reaches its turn"]
    return "host", True, []


def comms_api() -> object | None:
    """comms' API, or None when comms is not installed or does not speak the interface
    the launcher calls (`COMMS_INTERFACE`): the identity check and the Codex wrapper come
    with it."""
    if not modules.available("comms"):
        return None
    found = modules.load("comms", interface=COMMS_INTERFACE)
    return found.api if found.ok else None


def comms_wrapper(harness: str, api: object | None = None) -> bool:
    """Whether comms offers its wrapper for `harness`, `moxi comms <harness>`: its API
    names the harnesses in `WRAPPERS`. A comms older than that name offers only its
    Codex wrapper, which every comms that speaks the launcher's interface has. For Grok
    and Muse it is the terminal wrapper, `moxi comms terminal`, which comms offers with
    `TERMINAL_WRAPPER` true. False with no comms. `api` is comms' API when the caller has
    read it, else it is read."""
    if api is None:
        api = comms_api()
    if api is None:
        return False
    if harness in named_terminal.HARNESSES:
        return bool(getattr(api, "TERMINAL_WRAPPER", False))
    value = getattr(api, "WRAPPERS", None)
    if value is None or isinstance(value, str):
        return harness == "codex"
    try:
        return harness in frozenset(str(name) for name in value)
    except TypeError:
        return harness == "codex"


def comms_codex() -> bool:
    """Whether comms offers its Codex wrapper, `moxi comms codex`: every comms that speaks
    the launcher's interface does."""
    return comms_api() is not None


def comms_codex_resume() -> bool:
    """Whether comms' Codex wrapper resumes a thread it is told to resume
    (`moxi comms codex --name N --resume THREAD_ID`): its API says so with `CODEX_RESUME`
    set true. An older comms has no such constant, and its wrapper starts a new thread at
    every launch."""
    api = comms_api()
    return api is not None and bool(getattr(api, "CODEX_RESUME", False))


def comms_codex_instructions() -> bool:
    """Whether comms' Codex wrapper takes its caller's instructions file
    (`moxi comms codex --name N --instructions-file F`) and joins F's text after its own
    in the thread's developer instructions: its API says so with
    `CODEX_INSTRUCTIONS_FILE` set true. An older comms has no such constant, and its
    wrapper takes no file."""
    api = comms_api()
    return api is not None and bool(getattr(api, "CODEX_INSTRUCTIONS_FILE", False))


def comms_bind_wait(api: object | None) -> float | None:
    """How long, in seconds, comms' wrappers wait for their adapter to bind the name:
    `BIND_WAIT` in comms' API, the longest of their waits. None with no comms, or from a
    comms older than that name, whose wrappers all wait less than the launcher's own
    default bind wait."""
    value = getattr(api, "BIND_WAIT", None) if api is not None else None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return None
    return float(value)


def comms_acp_flags(api: object | None) -> frozenset[str] | None:
    """The host options comms' ACP wrapper (`moxi comms acp`) hands on to turns' ACP host,
    so an ACP launch with a comms name runs under it: `ACP_WRAPPER_FLAGS` in comms' API.
    None with no comms, and from a comms older than that name, whose wrapper takes fewer
    of the host's options than a launch may need."""
    value = getattr(api, "ACP_WRAPPER_FLAGS", None) if api is not None else None
    if value is None or isinstance(value, str):
        return None
    try:
        return frozenset(str(flag) for flag in value)
    except TypeError:
        return None


def comms_ends_on_bind_timeout(api: object | None) -> frozenset[str]:
    """The harnesses whose comms wrapper ends the launch (exit 75) when its bind isn't
    answered in its wait, and so never starts the harness without the name:
    `ENDS_ON_BIND_TIMEOUT` in comms' API. Empty with no comms, and from a comms older than
    that name, whose wrappers all start the harness anyway after their wait."""
    value = getattr(api, "ENDS_ON_BIND_TIMEOUT", None) if api is not None else None
    if value is None or isinstance(value, str):
        return frozenset()
    try:
        return frozenset(str(name) for name in value)
    except TypeError:
        return frozenset()


def comms_headless(api: object | None) -> frozenset[str]:
    """The harnesses whose comms wrapper takes `--headless`, `--exit` and `--brief`, so a
    headless launch of them may hold a comms name: `HEADLESS` in comms' API. Empty with no
    comms, and from a comms older than that name, whose wrappers take no headless flags."""
    value = getattr(api, "HEADLESS", None) if api is not None else None
    if value is None or isinstance(value, str):
        return frozenset()
    try:
        return frozenset(str(name) for name in value)
    except TypeError:
        return frozenset()


def comms_has_policy(api: object | None) -> bool:
    """Whether comms has policy directors, so its wrappers take `--no-policy-directors`:
    its API offers `policy_directors`. False with no comms, and from a comms older than
    that call, whose wrappers refuse the flag."""
    return api is not None and getattr(api, "policy_directors", None) is not None


def comms_steered_by(api: object | None) -> frozenset[str]:
    """The comms wrappers, by the word after `moxi comms`, that take `--steered-by` and
    `--lead`: `STEERED_BY_WRAPPERS` in comms' API. Empty with no comms, from a comms older
    than that name, and for a value of another kind, so a launch beside such a comms
    passes neither flag."""
    return _comms_wrappers(api, "STEERED_BY_WRAPPERS")


def comms_tools_now(kind: str | None, name: str | None, *,
                    env: Mapping[str, str] | None = None) -> bool:
    """Whether a new launch of the preset `name` of `kind` (neither: of none) gets
    `comms_tools` from the presets file: the preset's value, else that of `[defaults]`.
    For a replay of a launch recorded before the row was there. A preset that is gone
    leaves `[defaults]`; a file that can't be read, or a value that is no bool, is off,
    so no replay fails on it."""
    try:
        found = read(env=env)
    except (ConfigError, OSError):
        return False
    own = found.table(kind).get(name) if kind in KINDS and name else None
    for layer in (own.values if own is not None else {}, found.defaults):
        if catalog.COMMS_TOOLS in layer:
            return layer[catalog.COMMS_TOOLS] is True
    return False


def comms_tools_wrappers(api: object | None) -> frozenset[str]:
    """The comms wrappers, by the word after `moxi comms`, that take `--comms-tools`:
    `COMMS_TOOLS_WRAPPERS` in comms' API. Empty with no comms, from a comms older than
    that name, and for a value of another kind, so a launch beside such a comms passes
    no `--comms-tools`."""
    return _comms_wrappers(api, "COMMS_TOOLS_WRAPPERS")


def _comms_wrappers(api: object | None, name: str) -> frozenset[str]:
    """The set of wrapper names comms' API holds as `name`: empty with no comms, without
    the name, and for a value that is no set, tuple or list; names that are no text are
    left out."""
    value = getattr(api, name, None) if api is not None else None
    if not isinstance(value, (frozenset, set, tuple, list)):
        return frozenset()
    return frozenset(word for word in value if isinstance(word, str))


def codex_host() -> str | None:
    """turns' Codex host, when it can start here, else None: its script is installed in
    this environment, and turns says the host can start (`codex_host_available()`, true
    once turns' `codex` extra is installed). The script is installed with or without the
    extra, so the script alone does not count, and a turns that can't be reached at the
    interface the launcher calls has no host to offer."""
    from moxi import paths

    from . import first

    try:
        script = paths.script(CODEX_HOST)
    except FileNotFoundError:
        return None
    api = first.turns_api(quiet=True)
    available = getattr(api, "codex_host_available", None) if api is not None else None
    if available is None or not available():
        return None
    return str(script)


def opencode_host() -> str | None:
    """turns' OpenCode host, when it can start here, else None: its script is
    installed in this environment, and turns says the host can start
    (`opencode_host_available()`, true once an `opencode` binary resolves).
    A turns that can't be reached at the interface the launcher calls has no
    host to offer."""
    from moxi import paths

    from . import first

    try:
        script = paths.script(OPENCODE_HOST)
    except FileNotFoundError:
        return None
    api = first.turns_api(quiet=True)
    available = getattr(api, "opencode_host_available", None) if api is not None else None
    if available is None or not available():
        return None
    return str(script)


def acp_host() -> str | None:
    """turns' shared ACP host script, or None when it is not installed."""
    from moxi import paths

    try:
        return str(paths.script(ACP_HOST))
    except FileNotFoundError:
        return None


#: The turns interface that gives the ACP host's profile and command (`acp_profile`,
#: `acp_command`).
ACP_TURNS_INTERFACE = 7


def _turns_acp():
    """turns' API when it is installed and gives the ACP host's profile and command, else
    None."""
    if not modules.available("turns"):
        return None
    found = modules.load("turns", interface=ACP_TURNS_INTERFACE)
    return found.api if found.ok else None


def acp_profile(harness: str):
    """turns' ACP profile for `harness`, or None when turns, an interface that gives it,
    or the profile is absent. turns is an optional launcher dependency, reached only
    through its API."""
    api = _turns_acp()
    return None if api is None else api.acp_profile(harness)


def acp_command(harness: str, env: Mapping[str, str] | None = None) -> tuple[str, ...]:
    """The command turns' ACP host would start for `harness`, read as the host reads it
    (turns' `acp_command`: with its `acp.commands` override), so a launch is refused
    before its row is written rather than when the host starts. Refuses a harness with
    no profile, one the settings ask ACP v2 of, an empty command, and a command whose
    first word is not found as the launch's environment would find it (`shutil.which`
    on that environment's PATH, so a path, a PATH entry and a Windows extension are
    read as the host's start would read them)."""
    given = dict(os.environ if env is None else env)
    profile = acp_profile(harness)
    api = _turns_acp() if profile is not None else None
    if profile is None or api is None:
        raise NotYet("target", f"turns has no ACP profile for {harness}",
                     "launch with another target, or install a turns version that "
                     f"supports {harness} over ACP")
    try:
        command = tuple(api.acp_command(profile, given))
    except ValueError as exc:
        raise NotYet("target", str(exc),
                     f"set a command for {harness} in turns' acp.commands, take it out of "
                     "acp.v2_harnesses, or launch with another target") from None
    if shutil.which(command[0], path=given.get("PATH")) is None:
        raise NotYet("target", f"the ACP command for {harness} ({command[0]}) is not "
                     "found on PATH, so turns' ACP host could not start it",
                     f"install {command[0]}, put it on PATH, or set a command for "
                     f"{harness} in turns' acp.commands that is installed")
    return command


def _refused(refusal: Refused) -> NotYet:
    """The composer's refusal of a Codex launch, raised as the resolver's `NotYet`."""
    return NotYet(refusal.row, refusal.problem, refusal.hint)


def codex_host_refusal() -> str | None:
    """turns' reason its Codex host can't start on this system (its `codex_host_refusal`),
    or None: no reason, no turns at the interface the launcher calls, or a turns older
    than that call, beside which every Codex launch is composed as before it."""
    from . import first

    api = first.turns_api(quiet=True)
    ask = getattr(api, "codex_host_refusal", None) if api is not None else None
    reason = ask() if ask is not None else None
    return str(reason) if reason else None


def _codex_extra_installed() -> bool:
    """Whether turns' Codex host script and its codex extra are installed, whether or not
    the host can start on this system (turns' `codex_extra_installed`; a turns without
    that call answers `codex_host_available`)."""
    from moxi import paths

    from . import first

    try:
        paths.script(CODEX_HOST)
    except FileNotFoundError:
        return False
    api = first.turns_api(quiet=True)
    if api is None:
        return False
    ask = getattr(api, "codex_extra_installed", None) or \
        getattr(api, "codex_host_available", None)
    return bool(ask is not None and ask())


def _host_installed() -> bool:
    return codex_host() is not None


def _opencode_host_installed() -> bool:
    return opencode_host() is not None


def unix_sockets() -> bool:
    """Whether this Python has Unix sockets. Python has none on Windows. Two questions
    ask it: beside a turns that has no `codex_host_refusal`, whether a headless Codex
    launch without a comms name stays `codex exec` (`headless_without_sockets`); and,
    whatever turns says, whether a Codex launch takes `keep_warm` and `recycle_on_expiry`
    (`compose.codex.cache_row_problem`)."""
    import socket

    return hasattr(socket, "AF_UNIX")


def headless_without_sockets() -> bool:
    """Whether a headless Codex launch without a comms name stays `codex exec` for want of
    Unix sockets: beside a turns that has no `codex_host_refusal`, whose host can't run
    such a launch where this Python has no Unix sockets (`unix_sockets`). Beside a turns
    that answers `codex_host_refusal`, that answer alone says whether the host can start,
    so this is False. `mode_of`, the composer's `mode` and `rotation.steer_unreachable`
    ask it, so the three agree."""
    from . import first

    api = first.turns_api(quiet=True)
    if api is not None and getattr(api, "codex_host_refusal", None) is not None:
        return False
    return not unix_sockets()


def _named(request, found: Presets) -> Preset | None:
    seat = getattr(request, "seat", None)
    project = getattr(request, "project_preset", None)
    if seat and project:
        raise BadValue(None, "a launch names at most one preset",
                       "give --seat or --project-preset, not both")
    if seat:
        return found.get("seat", seat)
    if project:
        return found.get("project", project)
    return None


def _scratch_notes_dir(values: dict, sources: dict) -> None:
    """A scratch launch has no notes home: a `notes_dir` typed or set by its preset is
    refused by name, and one from `[defaults]`, which is set for every launch, is left
    out."""
    if sources.get("notes_dir") == DEFAULTS:
        values["notes_dir"], sources["notes_dir"] = "", LEFT_OUT
        return
    raise ScratchNotes("notes_dir", "a scratch launch keeps no notes, so it takes no "
                                    "notes_dir", "leave notes_dir out, or launch in a "
                                                 "folder of your own")


def _place(place: Mapping[str, object], caller: str, avail, what: str
           ) -> tuple[str | None, bool, object | None]:
    """(cwd, scratch, project) from the one place named, else the caller's directory. A
    new inbox one-off's folder is notes' for its slug, and no project's."""
    if place.get("scratch"):
        return None, True, None
    if place.get(INBOX):
        return inbox_dir(str(place[INBOX])), False, None
    key = _project_key_of(place)
    if key is not None:
        project = _get_project(key, what, avail)
        return str(project.root), False, project
    if HOME in place:
        place_dir = _home_path(str(place[HOME]), what, None)
    else:
        place_dir = str(place.get("cwd") or os.path.abspath(caller))
    return place_dir, False, _project_for(place_dir, avail)


#: The place row of a new notes inbox one-off, by its slug.
INBOX = "inbox"


class NotesUnreadable(Refused):
    """notes is installed and can't be read, so an inbox launch has no folder."""

    code = "notes-unreadable"


def inbox_dir(slug: str) -> str:
    """The folder notes keeps inbox one-off `slug` in, read through notes' API; it is made
    at launch (`make_inbox`). A slug notes' rule refuses is the catalog's `BadValue` with
    notes' own words; a notes that can't be read is `NotesUnreadable`."""
    api_ = _notes_api()
    try:
        return str(api_.inbox_dir(slug))
    except api_.BadSlug as exc:
        raise BadValue(INBOX, exc.reason, exc.fix or "give another slug") from None
    except (api_.NotesError, ConfigError, OSError) as exc:
        raise NotesUnreadable(INBOX, f"notes can't be read: {exc}",
                              "moxi doctor shows what is wrong") from None


def make_inbox(slug: str) -> str:
    """Make inbox one-off `slug`'s folder through notes' API, and return it; one there
    already is used as it is. What stops notes making it is an `OSError` with notes'
    words, as a launch's other files fail."""
    try:
        api_ = _notes_api()
    except NotesUnreadable as exc:
        raise OSError(exc.problem) from None
    try:
        return str(api_.make_inbox(slug))
    except (api_.NotesError, ConfigError) as exc:
        raise OSError(str(exc)) from None


def _notes_api():
    found = modules.load("notes", interface=1)
    if found.state != modules.PRESENT or getattr(found.api, "inbox_dir", None) is None:
        raise NotesUnreadable(INBOX, f"notes can't be read: {found.reason or 'it has no inbox'}",
                              "moxi doctor shows what is wrong")
    return found.api


def _project_key_of(values: Mapping[str, object]) -> str | None:
    if values.get("project"):
        return str(values["project"])
    home = values.get(HOME)
    if isinstance(home, str) and home and not _is_path(home):
        return home
    return None


def _is_path(text: str) -> bool:
    return "/" in text or "\\" in text or text.startswith(("~", "."))


def _home_path(home: str, what: str, problems: list | None) -> str | None:
    expanded = Path(home).expanduser()
    if expanded.is_absolute():
        return str(expanded)
    hint = "give an absolute path, or one starting with ~"
    if problems is None:
        raise BadValue(HOME, f"home is the relative path {home!r}", hint)
    problems.append(Problem(what, HOME, f"home is the relative path {home!r}", hint))
    return None


def off_posture_rows(harness: str, values: Mapping[str, object],
                     sources: Mapping[str, str],
                     defaults: Mapping[str, object], *,
                     given: catalog.Settings | None = None,
                     persons: bool = False) -> list[str]:
    """The rows of a `harness` launch that need `off_posture`: each posture row whose
    value, from the preset, typed or left out, differs from its effective default
    (`defaults`' value (`Layered.defaults`), else the shipped one), and the row that
    gives the launch's settings when what they hold is off posture (`given`,
    `catalog.Settings`), whichever layer they come from. A launch without `off_posture`
    is refused on the first. Over ACP, a mode row that takes fewer values there
    (`compose.acp.ACP_MODE_VALUES`) is measured against the saved `[defaults]` value
    only in a launch a person started (`persons`) and only where the mode takes that
    value; otherwise against its shipped default (`_acp_defaults`)."""
    defaults = _acp_defaults(harness, values, defaults, persons=persons)
    rows = [row.name for row in catalog.load(harness)
            if row.name in values
            and sources[row.name] in (PRESET, TYPED, LEFT_OUT)
            and row_off_posture(harness, row, values[row.name],
                                _posture_default(row, defaults))]
    return rows + ([given.row] if given is not None and given.off_posture else [])


def _acp_defaults(harness: str, values: Mapping[str, object],
                  defaults: Mapping[str, object], *,
                  persons: bool = False) -> Mapping[str, object]:
    """`defaults` as an ACP launch of `harness` measures its mode row against
    (`compose.acp.ACP_MODE_VALUES`): whole in a launch a person started (`persons`) whose
    saved value the mode takes, so that value is the effective default; without the mode
    row anywhere else, so its effective default is the shipped one and a mode chosen where
    nothing asks needs `off_posture` whatever `[defaults]` holds."""
    from .compose.acp import ACP_MODE_VALUES

    name, taken = ACP_MODE_VALUES.get(harness, (None, ()))
    if values.get("target") != "acp" or name not in defaults:
        return defaults
    if persons and defaults[name] in taken:
        return defaults
    return {key: value for key, value in defaults.items() if key != name}


def _acp_mode_taken(harness: str, values: Mapping[str, object],
                    row: str) -> tuple[str, ...] | None:
    """The values `row` takes on an ACP launch of `harness` where it takes fewer than on
    the harness's other targets (`compose.acp.ACP_MODE_VALUES`); None for any other row
    or target."""
    from .compose.acp import ACP_MODE_VALUES

    name, taken = ACP_MODE_VALUES.get(harness, (None, ()))
    return taken if values.get("target") == "acp" and row == name else None


def _saved_acp_mode(harness: str, values: Mapping[str, object],
                    defaults: Mapping[str, object]) -> object | None:
    """The saved `[defaults]` value of an ACP launch's mode row
    (`compose.acp.ACP_MODE_VALUES`) where it is one in which the harness asks nobody: a
    value the mode takes other than the row's shipped default. None for any other value,
    harness or target."""
    from .compose.acp import ACP_MODE_VALUES

    name, taken = ACP_MODE_VALUES.get(harness, (None, ()))
    if values.get("target") != "acp" or name is None or name not in defaults:
        return None
    saved = defaults[name]
    if saved not in taken or saved == catalog.load(harness)[name].default:
        return None
    return saved


def _is_saved_mode(harness: str, values: Mapping[str, object],
                   defaults: Mapping[str, object]) -> bool:
    """Whether an ACP launch's mode row holds its saved mode where nothing asks
    (`_saved_acp_mode`), from `[defaults]` or typed or set by the preset at that value."""
    from .compose.acp import ACP_MODE_VALUES

    saved = _saved_acp_mode(harness, values, defaults)
    return saved is not None and values.get(ACP_MODE_VALUES[harness][0]) == saved


def _persons_acp(request, harness: str, values: Mapping[str, object],
                 defaults: Mapping[str, object],
                 env: Mapping[str, str] | None) -> bool:
    """Whether a person started `request`, asked (`seat_names.is_persons_launch`) only for
    an ACP launch with a saved mode where nothing asks (`_saved_acp_mode`), the one launch
    the answer changes; False for every other launch, which walks no process for it."""
    if _saved_acp_mode(harness, values, defaults) is None:
        return False
    from . import seat_names

    return seat_names.is_persons_launch(request, env=env)


def _saved_line(harness: str, values: Mapping[str, object], case: str) -> str:
    """`compose.acp.saved_mode_line` for the launch's mode row's value."""
    from .compose.acp import ACP_MODE_VALUES, saved_mode_line

    value = values.get(ACP_MODE_VALUES[harness][0])
    return saved_mode_line(harness, value, case) or ""


def _settle_acp_mode(harness: str, values: dict, sources: dict, *,
                     off_posture: bool, persons: bool = False) -> list[str]:
    """The line of an ACP launch's mode row whose value only `[defaults]` gives, where
    the harness takes fewer values there (`compose.acp.ACP_MODE_VALUES`), for a value
    the launch leaves out: one the mode doesn't take, whoever started it, and one where
    nothing asks in a launch nobody can be shown to have started (not `persons`). With
    `off_posture` that one is set to the row's shipped default (`LEFT_OUT`) too: the
    composer would take it, and a default never takes the asking off for a launch nobody
    watches. A launch a person started takes its saved mode (`resolve`), and the row's
    shipped default says nothing."""
    from .compose.acp import ACP_MODE_VALUES, SAVED_NOT_TAKEN, SAVED_UNWATCHED

    name, taken = ACP_MODE_VALUES.get(harness, (None, ()))
    if values.get("target") != "acp" or name is None or sources.get(name) != DEFAULTS:
        return []
    row = catalog.load(harness)[name]
    value = values.get(name)
    if value in (None, row.default):
        return []
    if value not in taken:
        return [_saved_line(harness, values, SAVED_NOT_TAKEN)]
    if persons:
        return []
    line = _saved_line(harness, values, SAVED_UNWATCHED)
    if off_posture:
        values[name], sources[name] = row.default, LEFT_OUT
    return [line]


def row_off_posture(harness: str, row: catalog.Row, value: object,
                    default: object) -> bool:
    """Whether one posture row's value is off its effective default. A `settings` row is
    judged by what it holds instead where the launcher knows its keys
    (`catalog.POSTURE_SETTINGS`), so it is never off posture here."""
    return bool(row.posture) and value != default and not (
        row.name == "settings" and harness in catalog.POSTURE_SETTINGS)


def _posture_default(row, defaults: Mapping[str, object]):
    return _checked(row, defaults[row.name]) if row.name in defaults else row.default


def _check_posture_rows(harness, values, sources, defaults, off_posture, *,
                        given: catalog.Settings | None = None, from_page: bool = False,
                        env: Mapping[str, str] | None = None,
                        persons: bool = False) -> bool:
    """Refuse a launch whose posture rows are off their defaults without `off_posture`,
    but for the one row the prompts-off grant lets through (`no_ask_row`,
    `prompts_off_refusal`). `persons` says a person started it, which makes a saved ACP
    mode the effective default (`_acp_defaults`). Returns whether the grant let it
    through."""
    if values.get("target") == "acp":
        _check_launch_rule(harness, values)
    in_row = given if given is not None and given.row == "settings" else None
    if in_row is not None and in_row.posture:
        in_row.refuse(harness)
    if off_posture:
        return False
    rows = off_posture_rows(harness, values, sources, defaults, persons=persons)
    no_ask = no_ask_row(harness, values)
    granted, why = False, None
    if no_ask in rows:
        why = prompts_off_refusal(harness, no_ask, sources, from_page=from_page, env=env)
        if why is None:
            rows.remove(no_ask)
            granted = True
    for name in rows[:1]:
        raise OffPosture(name, values[name],
                         _posture_default(catalog.load(harness)[name],
                                          _acp_defaults(harness, values, defaults,
                                                        persons=persons)),
                         sources[name], why=why if name == no_ask else None,
                         taken=_acp_mode_taken(harness, values, name))
    if in_row is not None and in_row.unjudged:
        raise OffSettings(in_row, sources["settings"])
    return granted


#: The turns interface that gives the call-step guards an ACP host would load
#: (`acp_call_guards`) and the profile's `prompts_off_proved` and `no_ask_modes`.
ACP_GRANT_INTERFACE = 9


def no_ask_row(harness: str, values: Mapping[str, object]) -> str | None:
    """The ACP launch's mode row, the one turns' ACP host takes as `--mode`, when its value
    is a mode in which the harness asks nobody before a tool runs (the profile's
    `no_ask_modes`); None for any other launch."""
    if values.get("target") != "acp":
        return None
    modes = tuple(getattr(acp_profile(harness), "no_ask_modes", ()) or ())
    for row in catalog.load(harness):
        spelling = row.modes.get("acp")
        if spelling is not None and spelling.flag == "--mode" and row.name in values:
            return row.name if values[row.name] in modes else None
    return None


def prompts_off_refusal(harness: str, row: str, sources: Mapping[str, str], *,
                        from_page: bool, env: Mapping[str, str] | None = None
                        ) -> str | None:
    """Why the prompts-off grant doesn't let an ACP launch of `harness` set its mode row
    `row` to a mode in which nothing asks without `--off-posture`, or None when it does.
    The grant needs, in this order: the profile's `pre_tool_complete` and
    `prompts_off_proved`, a hook path that runs on this system, the row's value from the
    preset (`sources`), a launch not from the launcher page (`from_page`), and a call-step
    guard on that judges the harness's calls at its hook (turns' `acp_call_guards`, read
    in `env`). Where a harness condition fails and a guard covers its calls, the reason
    adds that those guards wouldn't see every call. A profile not proved that names a way
    past its guards (`prompts_off_gap`) is refused in those words."""
    profile = acp_profile(harness)
    hooks = getattr(profile, "hooks", None)
    systems = getattr(hooks, "systems", None)
    harness_why = (
        f"{harness}'s pre-tool hook wasn't shown to see every call"
        if not getattr(profile, "pre_tool_complete", False)
        else _unproved(harness, profile)
        if not getattr(profile, "prompts_off_proved", False)
        else f"{harness} has no hook path on this system"
        if hooks is None or (systems is not None and sys.platform not in systems)
        else None)
    if harness_why is not None:
        found = _call_guards(harness, env)
        named = () if found is None else (*found.judging, *found.asks_only)
        if named:
            harness_why += (f", so the guards that cover its calls ({', '.join(named)}) "
                            "wouldn't see every call")
        return harness_why
    source = sources.get(row)
    if source != PRESET:
        whose = {TYPED: "typed", LEFT_OUT: "left out"}.get(str(source), "not set")
        return f"the mode is {whose}, and only a preset's mode can"
    if from_page:
        return "it is launched from the launcher page, where the checkbox is the consent"
    found = _call_guards(harness, env)
    if found is None:
        return "turns gives no guard table the launcher can read"
    if not found.judging:
        if found.asks_only:
            return (f"{', '.join(found.asks_only)} name only ACP kinds of call, and "
                    f"{harness}'s hook gives no kind, so no guard would judge its calls")
        return f"no call-step guard covers {harness}'s calls, so nothing would deny one"
    return None


def _unproved(harness: str, profile) -> str:
    """Why the grant doesn't hold for a profile not proved for prompts off: its own words
    where it names a way past the guards (`prompts_off_gap`, which an older turns lacks)."""
    gap = getattr(profile, "prompts_off_gap", None)
    if isinstance(gap, str) and gap:
        return f"{harness}'s guards can't see every call with its prompts off: {gap}"
    return f"tests haven't shown {harness}'s guards still see every call with its prompts off"


def _call_guards(harness: str, env: Mapping[str, str] | None):
    """turns' `acp_call_guards` for `harness`, or None when no installed turns gives it."""
    if not modules.available("turns"):
        return None
    found = modules.load("turns", interface=ACP_GRANT_INTERFACE)
    if not found.ok or found.api is None:
        return None
    return found.api.acp_call_guards(harness, env=env)


def check_posture_files(harness: str, cwd: str, env: Mapping[str, str]) -> None:
    """Refuse an ACP launch in `cwd`, with the launch's environment, whose profile's
    `off_posture` names a file that gives the harness another permission posture than its
    default."""
    check = getattr(acp_profile(harness), "off_posture", None)
    if not callable(check):
        return
    reason = check(cwd, env)
    if reason:
        raise OffPostureFile("target", f"{harness} over ACP can't be shown to run in its "
                             f"default permission posture: {reason}",
                             "launch with --off-posture to allow it, or change that file")


def check_acp_guards(harness: str, cwd: str, env: Mapping[str, str]) -> tuple[str, ...]:
    """The lines an ACP launch in `cwd` shows for the guards that miss some of the harness's
    calls, as its profile's `reach` says them. Refuses the launch where a setting of the
    person's keeps calls from a guard that is on."""
    read = getattr(acp_profile(harness), "reach", None)
    reach = read(cwd, env) if callable(read) else None
    if reach is None:
        return ()
    if reach.refuse:
        raise GuardMissed("target", reach.refuse,
                          "change the setting it names, turn the guard off, or launch with "
                          "another target")
    return (reach.said,) if reach.said else ()


def acp_takes_off_posture(harness: str) -> bool:
    """Whether the ACP host checks this harness's files before each session it opens, so a
    launch that allows another posture has to tell it."""
    return callable(getattr(acp_profile(harness), "off_posture", None))


def _check_launch_rule(harness: str, values: Mapping[str, object]) -> None:
    """Refuse an ACP launch its profile's `launch_rule` refuses. `--off-posture` does not
    lift it; the host checks the same rule again at start, with the sign-in it reads."""
    profile = acp_profile(harness)
    rule = getattr(profile, "launch_rule", None)
    if not callable(rule):
        return
    reason = rule(dict(values), None)
    if reason:
        raise LaunchRule("target", f"{harness} over ACP refuses this launch: {reason}",
                         "change the launch, or launch with another target")


def _checked(row, value):
    return _unset_as_default(row, row.check(value))


def _unset_as_default(row, value):
    """A checked value; an unset path reads as the row's default."""
    return _fresh(row.default) if value is None else _fresh(value)


def _fresh(value):
    """`value`, a list copied, so no two launches share one."""
    return list(value) if isinstance(value, list) else value


def _avail(available: Callable[[str], bool] | None) -> Callable[[str], bool]:
    return available if available is not None else slots.links


def _show(value: object) -> str:
    return repr(value) if not isinstance(value, list) else "[" + ", ".join(
        map(repr, value)) + "]"


__all__ = [
    # keep-sorted start
    "Agent",
    "BadPreset",
    "CACHE_ROW_LEFT_OUT",
    "CACHE_TIMER_ROWS",
    "CODEX_START_CEILING",
    "COLD_GAP",
    "COMMS_INTERFACE",
    "ChildSaved",
    "ChildTable",
    "EMPTY_LIST_ROW",
    "ERROR",
    "FILLED",
    "GuardMissed",
    "HEADLESS_EXIT",
    "INBOX",
    "INLINE_TEXT",
    "KINDS",
    "LEFT_OUT",
    "LISTED",
    "LaunchRule",
    "Layered",
    "MODE_FROM_DEFAULTS",
    "NeedsProjects",
    "NotYet",
    "NotesUnreadable",
    "OffPosture",
    "OffPostureFile",
    "PER_SEAT",
    "PLACE",
    "PLACE_ROWS",
    "PostureBrief",
    "Preset",
    "PresetChanged",
    "PresetExists",
    "Presets",
    "PresetsBusy",
    "Problem",
    "ProjectsBusy",
    "ProjectsUnreadable",
    "Request",
    "Resolved",
    "Saved",
    "ScratchNotes",
    "UNSPELLED",
    "UnknownPreset",
    "UnknownProject",
    "Unsaved",
    "WARNING",
    "acp_takes_off_posture",
    "check",
    "check_acp_guards",
    "check_posture_files",
    "check_preset",
    "check_resume_brief",
    "codex_host_refusal",
    "comms_acp_flags",
    "comms_api",
    "comms_bind_wait",
    "comms_codex",
    "comms_codex_instructions",
    "comms_codex_resume",
    "comms_ends_on_bind_timeout",
    "comms_has_policy",
    "comms_headless",
    "comms_steered_by",
    "comms_tools_now",
    "comms_tools_wrappers",
    "comms_wrapper",
    "defaults_problems",
    "harness_of",
    "headless_without_sockets",
    "inbox_dir",
    "layered",
    "make_inbox",
    "mode_of",
    "needed",
    "no_ask_row",
    "off_posture_rows",
    "path",
    "project_agents",
    "projects_api",
    "prompts_off_refusal",
    "read",
    "remove",
    "remove_child",
    "resolve",
    "roles",
    "save",
    "save_child",
    "schema",
    "spelling",
    "target_of",
    "typed_child_values",
    # keep-sorted end
]
