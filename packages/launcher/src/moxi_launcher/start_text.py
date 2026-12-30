"""The `start_text_off` row: the start texts one launch goes without.

Each name is an entry of turns' start list (`start.order`) as it is written there: a
module, a file, or a `run:` program. A module that is not on the list but is installed
counts too, since comms also gives its text in other ways. The launcher stamps the names
under turns' `START_TEXT_OFF_ENV`; turns still asks, runs and waits for each entry at
every start of the session and drops only its text.

The launcher's own entry says who the agent is and what it was started for, and nothing
else does, so `refuse` refuses it. Nothing else stops a launch: too much start text does
no harm, so what can't be left out is a warning (`warnings`):

- a turns too old to know the stamp (`TURNS_INTERFACE`) gives every start text;
- a comms too old to leave its own out (`COMMS_NAME` missing from its API) gives it where
  comms' wrappers write it, and goes on with what continues it;
- a name that is neither on the start list nor an installed module leaves nothing out.

A launch in a project also goes without what the project leaves out: projects' interface
`PROJECTS_INTERFACE` gives the names (`packages_left_out`), read at each launch, resume and
relaunch (`project_off`) and carried on the resolution, and the composer keeps them under
`PROJECT_ROW`. A name the project leaves out is out, and a launch can only add to it:
`start_text_off = []` empties the launch's own list and brings none of the project's back.
`names` and `stamp_value` give the two lists together. The launcher's own entry in a
project's list is passed over (`PASSED`), and the launch goes on. With a projects too old
for it, or none, the project leaves nothing out; a config it can't read leaves nothing out
either, with a warning that says why (`UNREAD`).

A preview says what is off (`line`), the project's names apart from the launch's own
(`PROJECT_OFF`), which leaves out a text that stays, or that this launch gets no start text
at all (`reached`); and, in one line, a launcher's entry its project's list names, passed
over (`passed_line`).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass

from moxi import modules

from . import catalog

_log = logging.getLogger(__name__)

ROW = "start_text_off"
#: Where the composed values keep the names the launch's project leaves out, as projects
#: gave them when the launch was resolved.
PROJECT_ROW = "start_text_off_project"
#: projects' interface that has `packages_left_out`.
PROJECTS_INTERFACE = 5
#: turns' interface that has `START_TEXT_OFF_ENV` and takes `off` in `start_plan`.
TURNS_INTERFACE = 15
#: The name in comms' API that says comms leaves its own text out where turns' stamp names
#: it.
COMMS_NAME = "leaves_start_text_out"
#: The harness whose start plan is read for the start list, which is one for all of them.
PLAN_HARNESS = "claude"

OLD_TURNS = "start_text_off needs a newer moxi-turns; every start text stays"
OLD_COMMS = ("start_text_off needs a newer moxi-comms; comms' start text, or what "
             "continues it, stays")
#: What a preview says is off, and what it says where no start text reaches the session.
OFF = "start text off: {names}"
NOTHING = "start text off: nothing to take away here"
#: How a preview's `OFF` names what the launch's project leaves out, after the launch's own.
PROJECT_OFF = "from project {key}: {names}"
#: What a launch says when its project's list can't be read, and when the list names the
#: launcher's own text.
UNREAD = ("the packages project {key} leaves out can't be read, so it leaves none out: "
          "{reason}")
PASSED = ("project {key} leaves out {name}, which is passed over: its text tells the agent "
          "who it is and what it was started for")
UNKNOWN = ("start_text_off names {name}, which is neither on turns' start list nor an "
           "installed module, so no text is left out for it")


class LauncherText(catalog.Refused):
    """A `start_text_off` that names the launcher's own start text."""

    code = "launcher-start-text"


@dataclass(frozen=True)
class ProjectOff:
    """What a launch's project leaves out, read once (`project_off`): `names`, each once in
    the order written, the launcher's own entry taken out; `passed`, the launcher's entry
    when the list named it; `warning`, one line when the list can't be read."""

    names: tuple[str, ...] = ()
    passed: tuple[str, ...] = ()
    warning: str | None = None


def project_off(project_key: str | None) -> ProjectOff:
    """What project `project_key` leaves out now, from projects' `packages_left_out`.
    Nothing for no key, and without a projects that offers it (`PROJECTS_INTERFACE`). A
    config projects can't read leaves nothing out, with a warning that says why. Never
    raises."""
    if not project_key:
        return ProjectOff()
    found = modules.load("projects", interface=PROJECTS_INTERFACE)
    if not found.ok or not hasattr(found.api, "packages_left_out"):
        return ProjectOff()
    try:
        given = tuple(found.api.packages_left_out(project_key))
    except Exception as exc:  # noqa: BLE001 -- the launch goes on with every text
        reason = getattr(exc, "reason", None) or str(exc) or type(exc).__name__
        fix = getattr(exc, "fix", None)
        line = UNREAD.format(key=project_key, reason=f"{reason}; {fix}" if fix else reason)
        _log.warning("%s", line)
        return ProjectOff(warning=line)
    from .children import START_ENTRY

    listed = _once(given)
    return ProjectOff(names=tuple(name for name in listed if name != START_ENTRY),
                      passed=tuple(name for name in listed if name == START_ENTRY))


def _once(given) -> tuple[str, ...]:
    return tuple(dict.fromkeys(str(name) for name in given or () if str(name).strip()))


def own_names(values: Mapping[str, object]) -> tuple[str, ...]:
    """The names the launch's own `start_text_off` sets, each once, in order."""
    return _once(values.get(ROW))


def project_names(values: Mapping[str, object]) -> tuple[str, ...]:
    """The names the launch's project leaves out (`PROJECT_ROW`), each once, in order; never
    the launcher's own entry."""
    from .children import START_ENTRY

    return tuple(name for name in _once(values.get(PROJECT_ROW)) if name != START_ENTRY)


def names(values: Mapping[str, object]) -> tuple[str, ...]:
    """The names a launch of `values` goes without, each once, in order: the launch's own,
    then its project's."""
    return tuple(dict.fromkeys((*own_names(values), *project_names(values))))


def refuse(values: Mapping[str, object]) -> None:
    """Refuse `LauncherText` when `values` name the launcher's own entry."""
    from .children import START_ENTRY

    if START_ENTRY in own_names(values):
        raise LauncherText(
            ROW, f"start_text_off can't name {START_ENTRY}: its text tells the agent who "
                 "it is and what it was started for, and nothing else does",
            f"take {START_ENTRY} out of start_text_off")


def turns_takes_it() -> bool:
    """Whether the turns here knows the stamp."""
    return modules.load("turns", interface=TURNS_INTERFACE).ok


def comms_too_old() -> bool:
    """Whether the comms here can't leave its own text out. False with no comms, which has
    no text to leave out."""
    comms = modules.load("comms")
    return comms.ok and not hasattr(comms.api, COMMS_NAME)


def stamp_value(values: Mapping[str, object]) -> str | None:
    """What a launch of `values` stamps under turns' `START_TEXT_OFF_ENV`: the names it goes
    without, its project's and its own (`names`), as a JSON list, or None when there are
    none."""
    found = names(values)
    return json.dumps(list(found)) if found else None


def warnings(values: Mapping[str, object], *,
             env: Mapping[str, str] | None = None) -> tuple[str, ...]:
    """What a launch of `values` can't leave out, one line each. A module that is not
    installed is an unknown name, never an old one. Without turns nothing gives a start
    text by its list, so only comms is asked about. Never raises: a start list that can't
    be read names nothing unknown."""
    found = names(values)
    if not found:
        return ()
    lines = []
    turns = modules.load("turns")
    if turns.ok and not turns_takes_it():
        lines.append(OLD_TURNS)
    if "comms" in found and comms_too_old():
        lines.append(OLD_COMMS)
    listed = _start_list(turns.api, env) if turns.ok else None
    if listed is not None:
        lines += [UNKNOWN.format(name=name) for name in own_names(values)
                  if name not in listed and not modules.present(name)]
    return tuple(lines)


def _hosted(composition) -> bool:
    """Whether the session runs over ACP, under turns' Codex or OpenCode host, or behind
    comms' terminal wrapper."""
    from . import named_terminal

    return (composition.mode in ("acp", "host")
            or named_terminal.runs_named(composition.harness, composition.values))


def _comms_wrapper_writes(composition) -> bool:
    """Whether comms' own wrapper writes comms' text for the session: a hosted launch with
    an identity. Claude Code's comes through turns over ACP too, and turns drops it."""
    from . import compose

    return (_hosted(composition) and catalog.is_set(composition.values.get("identity"))
            and composition.harness not in compose.ADDITIONS)


def reached(composition) -> bool:
    """Whether start text reaches the session `composition` starts, read from how it is
    composed: over ACP or under turns' Codex or OpenCode host, behind comms' terminal
    wrapper, or as a Claude Code or Pi launch that loads turns, which stamps turns'
    `COMMANDS_ENV`. Any other launch runs the tool by itself."""
    from . import compose

    if _hosted(composition):
        return True
    turns = modules.load("turns")
    return (composition.harness in compose.ADDITIONS and turns.ok
            and getattr(turns.api, "COMMANDS_ENV", None) in composition.env)


def line(composition) -> str | None:
    """What a preview of `composition` says of the start texts it goes without: the names
    of the launch's own row as it has them, then those its project leaves out after
    `PROJECT_OFF`, a name both hold named once, under the project; or `NOTHING` where no
    start text reaches the session. A text that stays is not named, since `warnings` tells
    of it: every text with a turns too old, and comms' with a comms too old where its own
    wrapper writes it. None when that leaves no name, and when neither list names one."""
    if not names(composition.values):
        return None
    if not reached(composition):
        return NOTHING
    if not turns_takes_it():
        return None
    project = project_names(composition.values)
    own = tuple(name for name in own_names(composition.values) if name not in project)
    if ("comms" in (*own, *project) and _comms_wrapper_writes(composition)
            and comms_too_old()):
        own = tuple(name for name in own if name != "comms")
        project = tuple(name for name in project if name != "comms")
    parts = [", ".join(own)] if own else []
    if project:
        key = _project_key(composition.values)
        parts.append(PROJECT_OFF.format(key=key, names=", ".join(project)))
    return OFF.format(names="; ".join(parts)) if parts else None


def passed_line(composition) -> str | None:
    """The one line a preview of `composition` gives where its project's list names the
    launcher's own entry, which the launch passes over (`PASSED`); None where it doesn't."""
    from .children import START_ENTRY

    if START_ENTRY not in _once(composition.values.get(PROJECT_ROW)):
        return None
    key = _project_key(composition.values)
    return PASSED.format(key=key, name=START_ENTRY)


def _project_key(values: Mapping[str, object]) -> str:
    """The key of the launch's project as its values hold it (`project`)."""
    return str(values.get("project") or "") or "?"


def _start_list(turns, env: Mapping[str, str] | None) -> frozenset[str] | None:
    """Every entry of turns' start list, the ones it skips included, or None when it can't
    be read."""
    try:
        plan = turns.start_plan(PLAN_HARNESS, env)
    except Exception as exc:  # noqa: BLE001 -- the launch goes on
        _log.warning("turns' start list can't be read: %s", str(exc) or type(exc).__name__)
        return None
    return frozenset((*(e.name for e in plan.entries), *(name for name, _ in plan.skipped)))


__all__ = [
    "COMMS_NAME",
    "NOTHING",
    "OFF",
    "OLD_COMMS",
    "OLD_TURNS",
    "PASSED",
    "PROJECTS_INTERFACE",
    "PROJECT_OFF",
    "PROJECT_ROW",
    "ROW",
    "TURNS_INTERFACE",
    "UNKNOWN",
    "UNREAD",
    "LauncherText",
    "ProjectOff",
    "comms_too_old",
    "line",
    "names",
    "own_names",
    "passed_line",
    "project_names",
    "project_off",
    "reached",
    "refuse",
    "stamp_value",
    "turns_takes_it",
    "warnings",
]
