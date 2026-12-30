"""One home for an endpoint's process: the session's Moxi places must be the process's.

The registered modules' listeners run in the endpoint's own process. They, their threads
and their children read that process's environment, never the session's, so an endpoint
that loads them refuses a session whose environment puts Moxi's places elsewhere.
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Mapping

from moxi import names, paths
from moxi.config import ConfigError
from moxi.paths import Layout

#: The roots of a layout an endpoint compares between the session and its own process.
HOME_ROOTS = ("cache", "config", "data", "runtime", "state")


class OtherHome(ConfigError):
    """The session's environment puts one of Moxi's places elsewhere than the endpoint's
    own process does. The installed listeners run in this process, and they, their
    threads and their children read the process's own environment, so they would use
    another home than the session's: the endpoint does not start."""

    def __init__(self, place: str, session: str, process: str):
        problem = (f"the session's environment puts {place} at {session}, but this "
                   f"process's own environment puts it at {process}; the installed "
                   "listeners would use this process's")
        fix = "start the whole process with the session's environment"
        super().__init__(None, None, problem, fix)
        Exception.__init__(self, f"{problem}; {fix}")
        #: The place, and where the session's and the process's environments put it.
        self.place = place
        self.session_path = session
        self.process_path = process


def refuse_other_home(entries: Iterable, env: Mapping[str, str]) -> None:
    """Raise `OtherHome` when `env`, a session's environment, puts a root of the core's
    layout, or of a module that registers listeners in `entries`, elsewhere than this
    process's own environment does. Reads no file and imports no listener."""
    own = dict(os.environ)
    layouts = [("the core", paths.core())]
    layouts += [(module, Layout(module)) for module in sorted({e.module for e in entries})
                if names.is_module_name(module)]
    for name, layout in layouts:
        for kind in HOME_ROOTS:
            root = getattr(layout, f"{kind}_root")
            session, process = root(env), root(own)
            if session != process:
                raise OtherHome(f"the {kind} root of {name}", str(session), str(process))


__all__ = ["HOME_ROOTS", "OtherHome", "refuse_other_home"]
