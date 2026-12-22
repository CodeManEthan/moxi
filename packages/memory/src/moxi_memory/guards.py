"""memory's guard for turns: the snapshot-read guard (`moxi_memory.snapshot_guard`).

turns reads `GUARDS` from the `moxi.turns.guards` entry `memory`, so the guard's id is
`memory.snapshot-read`. It covers every call of Claude Code and Pi, Codex's and
OpenCode's shell and write calls, Copilot's shell, reads, searches and writes, and Muse's
shells, reads, searches and writes, the main loop's and every subagent's, and runs only in a
snapshot seat: its `sessions` function, `snapshot_guard.in_seat`, turns it on in a session
whose launch set `MOXI_MEMORY_SNAPSHOT` while memory's `guard.snapshot_read` reads true
there. It fails closed, as the judge itself does: a break refuses the call.

`SETTING_KEYS` beside `GUARDS` names, per guard, memory's settings that can move its
verdict: `guard.snapshot_read`, which `in_seat` reads. It reads it through
`settings.read`, which checks the whole config, so memory's other keys are read too, but
only to say whether the config is valid; one that isn't turns the guard on. The launch's
stamp is no setting, and the judge reads none of memory's settings.

turns' loader is the only importer of this module.
"""

from __future__ import annotations

from moxi_turns import Guard

from .snapshot_guard import CALLS, GUARD_NAME, SETTING

GUARDS = (
    Guard(name=GUARD_NAME, calls=CALLS, judge="moxi_memory.snapshot_guard:judge",
          on_error="deny", deadline_ms=1000, sessions="moxi_memory.snapshot_guard:in_seat",
          doc="In a memory snapshot seat, refuse an agent's call that reads, searches or "
              "writes a live notes folder, Moxi's module folders or a transcript or "
              "history file, writes in the snapshot, changes a variable the seat was "
              "launched with, or names a loopback address."),
)

#: memory's settings that can move each guard's verdict, by the guard's name.
SETTING_KEYS = {
    GUARD_NAME: (SETTING,),
}

__all__ = [
    # keep-sorted start
    "GUARDS",
    "SETTING_KEYS",
    # keep-sorted end
]
