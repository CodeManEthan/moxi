"""The lead's reading: whether a session's agent is the lead of a project tracked with
rounds.

`is_tracked_lead(env)` answers one question about a session, for what its start tells
the lead of a tracked project. It asks about the agent's name alone, never about the
session's folder or a project the session is in: no stamp says which project a session
is in, and a project's key need not be its folder's name. So the lead of a tracked
project gets yes wherever it works.

The agent's name is the session's comms name (`start_lines.COMMS_NAME_ENV`, read as the
start lines read it, without loading comms), with any `@scope` left off. The answer is
yes when some project whose key is in `tracked_projects`, in any case, has that name as
its `lead` in projects' registry, the lead's own `@scope` left off too, the two names
then compared as written. It is no without comms, with no name or one that is not a
name, without projects or with a registry that can't be read, with rounds' config
unreadable or the list empty, and for a tracked project whose lead is empty.

It reads the environment, rounds' config and projects' registry, and writes nothing.
Under a test whose config or registry no Moxi variable places it raises `UnfencedTest`,
as every read of them does.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

from moxi.config import ConfigError

from . import folders, start_lines
from . import settings as own
from .errors import RoundsError


def is_tracked_lead(env: Mapping[str, str] | None = None, *, settings=None) -> bool:
    """Whether the agent of the session whose environment is `env` (this process's when
    None) is the lead of a project in `tracked_projects`. `settings` are rounds' own,
    read when None."""
    from moxi import modules

    env = os.environ if env is None else env
    key = start_lines.key_of(env.get(start_lines.COMMS_NAME_ENV))
    if key is None or not modules.available("comms"):
        return False
    try:
        settings = own.load() if settings is None else settings
    except ConfigError:
        return False
    tracked = {one.casefold() for one in settings[own.TRACKED] if isinstance(one, str)}
    if not tracked or not modules.available("projects"):
        return False
    try:
        found = folders.leads()
    except RoundsError:
        return False
    return any(project.casefold() in tracked and isinstance(lead, str) and lead
               and lead.split("@", 1)[0] == key for project, lead in found)


__all__ = ["is_tracked_lead"]
