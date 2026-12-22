"""services' guard for turns: the schedule guard (`moxi_services.schedule`).

turns reads `GUARDS` from the `moxi.turns.guards` entry `services`, so the guard's id is
`services.schedule`. It covers Claude Code's `Bash`, `Monitor` and `PowerShell`, Codex's
`Bash`, OpenCode's `bash` and `shell` and Pi's `bash` and `powershell`, the main loop's and
every subagent's, and runs only while services' switch `schedule_guard.enabled` is on, or
when turns' `guards.run` names `services.schedule`.

Its pre-filter (`schedule.MATCH`, read case-blind) passes only a command that may turn a
schedule or a login service on, or reach an approval: a scheduler word with a turn-on
verb after it (`systemctl` and `enable`), `at`, `batch` or `crontab`, a D-Bus client with
`systemd1`, `approve` or `decline`, or a word that types into a terminal. So `systemctl
status`, `reg query` and `launchctl list` never reach the judge.

It fails closed (`on_error = "deny"`): a judge that raises or overruns its bound refuses
the call, which then already looks like a turn-on, an approval aim or terminal typing; the
fix is the `moxi services` command.

The guard declares the rows of `schedule.CALLS` whose harness turns' guard table
(`moxi_turns.guards.HARNESSES`) lists when this module is imported, since turns' loader
refuses a guard that names a harness it doesn't know.

turns is reached through `moxi.modules.load`, since services installs it only as an extra;
turns' loader is the only importer of this module, so turns is there when it runs.
"""

from __future__ import annotations

import importlib

from moxi import modules

from .schedule import CALLS, DEADLINE_MS, MATCH, NAME, SWITCH

_turns = modules.load("turns")
if not _turns.ok or _turns.api is None:
    raise ImportError(f"services' guards need turns, which is {_turns.state}")

#: The harnesses turns' guards may name, as turns says at import.
_TURNS_HARNESSES = importlib.import_module("moxi_turns.guards").HARNESSES
#: The rows of `CALLS` turns can register.
DECLARED_CALLS = {harness: tools for harness, tools in CALLS.items()
                  if harness in _TURNS_HARNESSES}

GUARDS = (
    _turns.api.Guard(
        name=NAME, calls=DECLARED_CALLS, who="any", match={"command": MATCH},
        match_flags="i", judge="moxi_services.schedule:judge", on_error="deny",
        deadline_ms=DEADLINE_MS, switch=SWITCH,
        doc="Refuse an agent's shell command that turns on a timer, a scheduled job or a "
            "login service, or that would answer an approval request, and send it to "
            "moxi services, which asks the operator's approval."),
)

__all__ = ["GUARDS"]
