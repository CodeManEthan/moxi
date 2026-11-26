"""fleet's library for other modules.

`LEAD_ENV` is the variable that makes a session the fleet lead: the launcher's
`lead_fleet` row stamps it, or a person sets it by hand on a launch. `is_lead(env)` says
whether an environment carries it. `parts(env)` and `text(env)` are what a fleet lead
started here reads at its start: the role and the task paths for the modules installed,
then the tool list. They are the same on every harness.

Nothing of fleet beyond this file is imported until `parts` or `text` is called.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

#: Set to 1 in a session's environment, it makes the session the fleet lead.
LEAD_ENV = "MOXI_FLEET_LEAD"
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
    the `launcher_owner` setting; `env` is the environment the config and the
    catalogue are found from (this process's when None)."""
    from . import belt, role, settings

    tools = belt.read(env)
    present = {tool.name for tool in tools.present}
    return Parts(role.render(present, launcher_owner=settings.owner(env)),
                 belt.lines(tools))


def text(env: Mapping[str, str] | None = None) -> str:
    """The fleet lead's start text as one string (`parts(env).text()`)."""
    return parts(env).text()


__all__ = ["LEAD_ENV", "NOT_LEAD", "Parts", "is_lead", "parts", "text"]
