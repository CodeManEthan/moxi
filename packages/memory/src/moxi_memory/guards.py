"""memory's guard for turns: the snapshot-read guard (`moxi_memory.snapshot_guard`).

turns reads `GUARDS` from the `moxi.turns.guards` entry `memory`, so the guard's id is
`memory.snapshot-read`. It covers every call of Claude Code and Pi, Codex's and
OpenCode's shell and write calls, Copilot's shell, reads, searches and writes, and Muse's
shells, reads, searches and writes, the main loop's and every subagent's, and runs only in a
snapshot seat: its `sessions` function, `snapshot_guard.in_seat`, turns it on in a session
whose launch set `MOXI_MEMORY_SNAPSHOT` while memory's `guard.snapshot_read` reads true
there. It fails closed, as the judge itself does: a break refuses the call.

turns' loader is the only importer of this module.
"""

from __future__ import annotations

from moxi_turns import Guard

from .snapshot_guard import CALLS, GUARD_NAME

GUARDS = (
    Guard(name=GUARD_NAME, calls=CALLS, judge="moxi_memory.snapshot_guard:judge",
          on_error="deny", deadline_ms=1000, sessions="moxi_memory.snapshot_guard:in_seat",
          doc="In a memory snapshot seat, refuse an agent's call that reads, searches or "
              "writes a live notes folder, Moxi's module folders or a transcript or "
              "history file, writes in the snapshot, changes a variable the seat was "
              "launched with, or names a loopback address."),
)

__all__ = ["GUARDS"]
