"""services' guards for turns: the schedule guard (`moxi_services.schedule`), in two parts.

turns reads `GUARDS` from the `moxi.turns.guards` entry `services`, so their ids are
`services.schedule` and `services.schedule-scripts`. Each covers Claude Code's `Bash`, `Monitor` and `PowerShell`, Codex's
`Bash`, OpenCode's `bash` and `shell` and Pi's `bash` and `powershell`, the main loop's and
every subagent's, and runs only while services' switch `schedule_guard.enabled` is on, or
when turns' `guards.run` names it. Both refuse in the same words.

`services.schedule` reads a call whose own text may turn something on. Its pre-filter
(`schedule.MATCH`, read case-blind) passes only a command that may turn a schedule or a
login service on, or reach an approval: a scheduler word with a turn-on verb after it
(`systemctl` and `enable`), `at`, `batch` or `crontab` where a command may start, a D-Bus
client with `systemd1`, `moxi services` with `approve` or `decline`, or a program that
types into a terminal with the word that makes it type, and a scheduler command whose text
names services' approval watch (`services-approvals`, `services.approvals`). So
`systemctl status`, `reg query`, `launchctl list`, `tmux ls`, `git log --grep crontab`
and a stop of any other unit never reach the judge.

It fails closed (`on_error = "deny"`): a judge that raises or overruns its bound refuses
the call, which then already looks like a turn-on, an approval aim or terminal typing; the
fix is the `moxi services` command.

`services.schedule-scripts` reads the other calls that may run a script file (`bash
setup.sh`, `./setup.sh`, `source x.sh`, `pwsh x.ps1`; `schedule.SCRIPT_MATCH`), and refuses
one whose script turns something on. A call the first pre-filter takes it passes unread, so
each call is judged once. Its pre-filter takes many ordinary calls, so it fails open
(`on_error = "allow"`): a judge that raises or overruns lets the call through.

Each guard declares the rows of `schedule.CALLS` whose harness turns' guard table
(`moxi_turns.guards.HARNESSES`) lists when this module is imported, since turns' loader
refuses a guard that names a harness it doesn't know.

turns is reached through `moxi.modules.load`, since services installs it only as an extra;
turns' loader is the only importer of this module, so turns is there when it runs.
"""

from __future__ import annotations

import importlib

from moxi import modules

from .schedule import (
    CALLS, DEADLINE_MS, MATCH, NAME, SCRIPT_MATCH, SCRIPTS_NAME, SWITCH,
)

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
    _turns.api.Guard(
        name=SCRIPTS_NAME, calls=DECLARED_CALLS, who="any",
        match={"command": SCRIPT_MATCH}, match_flags="i",
        judge="moxi_services.schedule:judge_scripts", on_error="allow",
        deadline_ms=DEADLINE_MS, switch=SWITCH,
        doc="Refuse an agent's shell command that runs a script file which turns on a "
            "timer, a scheduled job or a login service, and send it to moxi services. A "
            "script it can't read runs."),
)

__all__ = ["GUARDS"]
