"""fleet's library for other modules.

`LEAD_ENV` is the variable that makes a session the fleet lead: the launcher's
`lead_fleet` row stamps it, or a person sets it by hand on a launch. `is_lead(env)` says
whether an environment carries it. `parts(env)` and `text(env)` are what a fleet lead
started here reads at its start: the role and the task paths for the modules installed,
then the tool list. They are the same on every harness. `instructions(env)` gives
the launcher that text with a heading that dates the tool list to the launch.

The tool list of all three is the one for a session's start. turns gives each package
that announces a `START_LINE` a line of its own at a start, so the list leaves that
package out, unless its start text is off for the session of `env`, and says in one
sentence that it left some out. `moxi fleet show` lists every module.

Nothing of fleet beyond this file is imported until the text or its parts are read.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

#: Set in a session's environment, it makes the session the fleet lead.
LEAD_ENV = "MOXI_FLEET_LEAD"
#: Set by a launcher that carries the lead's text in the launch's instructions.
LEAD_IN_INSTRUCTIONS = "instructions"
#: Values of `LEAD_ENV` that leave a session an ordinary one.
NOT_LEAD = ("", "0")


@dataclass(frozen=True)
class Parts:
    """The fleet lead's start text in its parts: `role`, the role and the five task
    paths, and `tools`, the tool list (empty when there is nothing to list)."""

    role: str
    tools: str

    def text(self) -> str:
        """The parts as the start row gives them: the role, a blank line, the tools."""
        return "\n\n".join(part for part in (self.role, self.tools) if part)


def is_lead(env: Mapping[str, str] | None) -> bool:
    """Whether `env` makes its session the fleet lead: it carries `LEAD_ENV`, set to
    something other than empty or 0."""
    return bool(env) and str(env.get(LEAD_ENV, "")).strip() not in NOT_LEAD


def parts(env: Mapping[str, str] | None = None) -> Parts:
    """The fleet lead's start text, read now from the modules installed here and from
    the `launcher_owner` setting; `env` is the session's environment, which the config
    and the catalogue are found from and which says what is off for the session (this
    process's when None). The tool list leaves out each module that announces a
    `START_LINE` and is not off for the session; the role and the task paths are built
    for every module installed."""
    return _parts(env, whole=False)


def _parts(env: Mapping[str, str] | None, *, whole: bool) -> Parts:
    """The lead's text with the whole tool list (`whole`, what `moxi fleet show` prints)
    or with the list a session reads at its start."""
    from . import belt, role, settings

    tools = belt.read(env)
    present = {tool.name for tool in tools.present}
    return Parts(role.render(present, launcher_owner=settings.owner(env)),
                 belt.lines(tools if whole else belt.at_start(tools, env)))


def text(env: Mapping[str, str] | None = None) -> str:
    """The fleet lead's start text as one string (`parts(env).text()`)."""
    return parts(env).text()


def instructions(env: Mapping[str, str] | None = None) -> str:
    """The fleet lead's text for the launch's instructions, read at composition: the
    start text of `parts(env)` under a heading that dates the tool list to the launch."""
    from . import belt

    lead = parts(env)
    tools = lead.tools.replace(
        belt.HEADER,
        "Moxi here as of this launch (`moxi fleet show` gives the current list, "
        "`moxi help <module>` lists a module's verbs):",
        1,
    )
    return Parts(lead.role, tools).text()


__all__ = [
    "LEAD_ENV",
    "LEAD_IN_INSTRUCTIONS",
    "NOT_LEAD",
    "Parts",
    "instructions",
    "is_lead",
    "parts",
    "text",
]
