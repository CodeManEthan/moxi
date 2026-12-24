"""browsers' guard for turns: the profile-open guard (`moxi_browsers.guard`).

turns reads `GUARDS` from the `moxi.turns.guards` entry `browsers`, so the guard's id is
`browsers.profile-open`. It covers Antigravity's run_command, manage_task, run_workflow,
edit_file, write_file and call_mcp_tool, Claude Code's Bash, Write, Edit, MultiEdit and
NotebookEdit, Codex's shell call and `apply_patch`, Grok's `run_terminal_command`,
`monitor`, `write`, `search_replace` and `use_tool`, Muse's bash, bash_input, monitor,
powershell, powershell_input, write_file and edit_file, OpenCode's bash, write and edit,
and Pi's bash, powershell, write and edit, with each harness's MCP `browser_navigate` and
`browser_tabs` tools, the main loop's and every subagent's. It runs only when turned on:
by browsers' switch `guard.profile_open`, which ships off, or by naming
`browsers.profile-open` on turns' `guards.run`. The judge raises when it can't check a
call, and the guard declares `on_error = "allow"`: turns then lets the call run with one
line that says it was not checked, and the doctor's `guard` row shows the fault.

`SETTING_KEYS` names the settings of browsers that can move its verdict.

The guard declares the rows of `guard.CALLS` whose harness turns' guard table
(`moxi_turns.guards.HARNESSES`) lists when this module is imported, since turns' loader
refuses a guard that names a harness it doesn't know.

turns is reached through `moxi.modules.load`, since browsers installs it only as an extra;
turns' loader is the only importer of this module, so turns is there when it runs.
"""

from __future__ import annotations

import importlib

from moxi import modules

from .guard import CALLS, GUARD_NAME, SWITCH

_turns = modules.load("turns")
if not _turns.ok or _turns.api is None:
    raise ImportError(f"browsers' guards need turns, which is {_turns.state}")

#: The harnesses turns' guards may name, as turns says at import.
_TURNS_HARNESSES = importlib.import_module("moxi_turns.guards").HARNESSES
#: The rows of `CALLS` turns can register.
DECLARED_CALLS = {harness: tools for harness, tools in CALLS.items()
                  if harness in _TURNS_HARNESSES}

#: The judge's bound: a removing `find` walks the protected folders below it for up to
#: `guard.WALK_S`, and a judge that overruns its bound lets the call run.
DEADLINE_MS = 2000

GUARDS = (
    _turns.api.Guard(
        name=GUARD_NAME, calls=DECLARED_CALLS, who="any", judge="moxi_browsers.guard:judge",
        on_error="allow", switch=SWITCH, deadline_ms=DEADLINE_MS,
        doc="Refuse an agent's tool call that would start, attach to, copy or change a "
            "registered browser profile's store, copy a signed-in store, open a denied "
            "page in a profile's browser, or change browsers' config or state by hand."),
)

#: The settings of browsers that can move each guard's verdict, by the guard's name.
SETTING_KEYS = {
    "profile-open": ("challenge.urls", "deny.urls", "doctor.scan_dirs", "engines",
                     "guard.profile_open", "profiles"),
}

__all__ = [
    "GUARDS",
    "SETTING_KEYS",
]
