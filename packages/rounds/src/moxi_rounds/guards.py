"""rounds' guard for turns: the watched-paths guard (`moxi_rounds.watching`).

turns reads `GUARDS` from the `moxi.turns.guards` entry `rounds`, so the guard's id is
`rounds.watched-paths`. It covers the file-writing tools (Claude Code's Write and Edit,
Codex's apply_patch, Copilot's Write and Edit, Muse's write_file and edit_file,
OpenCode's and Pi's write and edit), the main loop's and every
subagent's, and runs only when turned on: by rounds' switch `watched_paths_guard.enabled`,
which the install settles, off by default, and lists, or by naming `rounds.watched-paths` on turns' `guards.run`.
A project's `watched_paths` say what it matches once it runs, never whether it runs. It
adds a line and never refuses; a break lets the call run, as the judge itself does on
any error.

`SETTING_KEYS` beside `GUARDS` names, per guard, rounds' settings that can move its
verdict: the switch. The judge also reads `projects`, for each project's `watched_paths`,
and every key rounds' own check of its config reads, but a guard that never refuses has no
verdict for them to move.

turns is reached through `moxi.modules.load`, since rounds installs it only as an extra;
turns' loader is the only importer of this module, so turns is there when it runs.
"""

from __future__ import annotations

from moxi import modules

from .watching import CALLS, NAME, SWITCH

_turns = modules.load("turns")
if not _turns.ok or _turns.api is None:
    raise ImportError(f"rounds' guards need turns, which is {_turns.state}")

GUARDS = (
    _turns.api.Guard(
        name=NAME, calls=CALLS, who="any", judge="moxi_rounds.watching:judge",
        on_error="allow", switch=SWITCH,
        doc="After a write to a path a project's watched_paths names, add one line with "
            "the entry's note and the skills to load; it never refuses."),
)

#: rounds' settings that can move each guard's verdict, by the guard's name.
SETTING_KEYS = {
    NAME: (SWITCH,),
}

__all__ = [
    # keep-sorted start
    "GUARDS",
    "SETTING_KEYS",
    # keep-sorted end
]
