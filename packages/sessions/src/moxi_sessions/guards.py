"""sessions' guard for turns: the transcript-read guard (`moxi_sessions.readguard`).

turns reads `GUARDS` from the `moxi.turns.guards` entry `sessions`, so the guard's id is
`sessions.transcript-read`. It covers Claude Code's Read, Grep, Glob and Bash, Codex's
shell calls, Copilot's Read, Grep, Glob and Bash, Muse's read_file, search and shell tools
(bash, bash_input, monitor, powershell, powershell_input) and Pi's read, grep, find, ls,
bash and powershell, the main loop's and every subagent's, and runs only when turned on:
by sessions' switch `guard.transcript_read`, which the install asks about, or by naming
`sessions.transcript-read` on turns' `guards.run`. A break lets the call run, as the
judge itself does on any error.

The guard declares the rows of `readguard.CALLS` whose harness turns' guard table
(`moxi_turns.guards.HARNESSES`) lists when this module is imported, since turns' loader
refuses a guard that names a harness it doesn't know. A row whose harness turns' table
doesn't list is left out of the declaration, so it isn't judged, and comes on by itself
once turns lists its harness; `readguard.decide` judges by every row.

turns is reached through `moxi.modules.load`, since sessions installs it only as an extra;
turns' loader is the only importer of this module, so turns is there when it runs.
"""

from __future__ import annotations

import importlib

from moxi import modules

from .readguard import CALLS, NAME, SWITCH

_turns = modules.load("turns")
if not _turns.ok or _turns.api is None:
    raise ImportError(f"sessions' guards need turns, which is {_turns.state}")

#: The harnesses turns' guards may name, as turns says at import.
_TURNS_HARNESSES = importlib.import_module("moxi_turns.guards").HARNESSES
#: The rows of `CALLS` turns can register.
DECLARED_CALLS = {harness: tools for harness, tools in CALLS.items()
                  if harness in _TURNS_HARNESSES}

GUARDS = (
    _turns.api.Guard(
        name=NAME, calls=DECLARED_CALLS, who="any", judge="moxi_sessions.readguard:judge",
        on_error="allow", switch=SWITCH,
        doc="Refuse an agent's Read, Grep, Glob or shell read of a harness transcript "
            "(Copilot's, Muse's read_file, search and shell tools, and Pi's read, grep, "
            "find, ls, bash or powershell too), and point it to moxi sessions read."),
)

__all__ = ["GUARDS"]
