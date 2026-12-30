"""notes' guard for turns: the home-paths guard (`moxi_notes.homeguard`).

turns reads `GUARDS` from the `moxi.turns.guards` entry `notes`, so the guard's id is
`notes.home-paths`. It covers the file-writing tools (Claude Code's Write and Edit, Codex's
apply_patch, OpenCode's and Pi's write and edit), the main loop's and every subagent's, and
runs when notes' switch `guard.home_paths` is on or turns' `guards.run` names
`notes.home-paths`. `moxi notes setup` asks about the switch. A new install settles it
on by default without asking. The guard tells and never refuses. A break lets the call
run, as the judge itself does on any error.

`SETTING_KEYS` names the notes settings that can move its verdict: its switch and
`prefix`. `root` and `exclude` are left out, though the judge reads both: they are places
on this machine (the notes' folder, and folders the notes leave out), and another machine
has its own.

turns' loader is the only importer of this module.
"""

from __future__ import annotations

from moxi_turns import Guard

from .homeguard import CALLS, NAME, SWITCH

GUARDS = (
    Guard(name=NAME, calls=CALLS, who="any", judge="moxi_notes.homeguard:judge",
          on_error="allow", switch=SWITCH,
          doc="Tell an agent whose note under the notes root spells your home folder or "
              "your login to write ~/ and session ids instead; it never refuses."),
)

#: Each guard's settings of notes that can move its verdict, by its name: what turns'
#: `setting_keys` carries to a cloud session's setup.
SETTING_KEYS = {
    "home-paths": ("guard.home_paths", "prefix"),
}

__all__ = [
    "GUARDS",
    "SETTING_KEYS",
]
