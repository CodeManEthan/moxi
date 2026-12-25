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

A preview says what is off (`line`), which leaves out a text that stays, or that this
launch gets no start text at all (`reached`).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping

from moxi import modules

from . import catalog

_log = logging.getLogger(__name__)

ROW = "start_text_off"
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
UNKNOWN = ("start_text_off names {name}, which is neither on turns' start list nor an "
           "installed module, so no text is left out for it")


class LauncherText(catalog.Refused):
    """A `start_text_off` that names the launcher's own start text."""

    code = "launcher-start-text"


def names(values: Mapping[str, object]) -> tuple[str, ...]:
    """The names a launch of `values` sets, each once, in order."""
    given = values.get(ROW) or ()
    return tuple(dict.fromkeys(str(name) for name in given if str(name).strip()))


def refuse(values: Mapping[str, object]) -> None:
    """Refuse `LauncherText` when `values` name the launcher's own entry."""
    from .children import START_ENTRY

    if START_ENTRY in names(values):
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
    """What a launch of `values` stamps under turns' `START_TEXT_OFF_ENV`: its names as a
    JSON list, or None when it names none."""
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
        lines += [UNKNOWN.format(name=name) for name in found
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
    as the row has them, or `NOTHING` where no start text reaches the session. A text that
    stays is not named, since `warnings` tells of it: every text with a turns too old, and
    comms' with a comms too old where its own wrapper writes it. None when that leaves no
    name, and when the row names none."""
    found = names(composition.values)
    if not found:
        return None
    if not reached(composition):
        return NOTHING
    if not turns_takes_it():
        return None
    if "comms" in found and _comms_wrapper_writes(composition) and comms_too_old():
        found = tuple(name for name in found if name != "comms")
    return OFF.format(names=", ".join(found)) if found else None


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
    "ROW",
    "TURNS_INTERFACE",
    "UNKNOWN",
    "LauncherText",
    "comms_too_old",
    "line",
    "names",
    "reached",
    "refuse",
    "stamp_value",
    "turns_takes_it",
    "warnings",
]
