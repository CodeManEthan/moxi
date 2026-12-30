"""services' guards for turns: the schedule guard in two parts, the prompt-approval
guard and the background-shell reminder.

turns reads `GUARDS` from the `moxi.turns.guards` entry `services`, so their ids are
`services.schedule`, `services.schedule-scripts`, `services.prompt-approval` and
`services.background-shell`. Each of
the first two covers Claude Code's `Bash`, `Monitor` and `PowerShell`, Codex's
`Bash`, OpenCode's `bash` and `shell` and Pi's `bash` and `powershell`, the main loop's and
every subagent's, and runs only while services' switch `schedule_guard.enabled` is on, or
when turns' `guards.run` names it. Both refuse in the same words.

`services.schedule` reads a call whose own text may turn something on. Its pre-filter
(`schedule.MATCH`, read case-blind) passes only a command that may turn a schedule or a
login service on, or reach an approval: a scheduler word with a turn-on verb after it
(`systemctl` and `enable`), `at`, `batch` or `crontab` where a command may start, a D-Bus
client with `systemd1`, `moxi services` with `approve` or `decline`, `launcher` followed by
`answer` in a text that holds `moxi`, or a program that types into a terminal with the word
that makes it type, and a scheduler command whose text names services' approval watch
(`services-approvals`, `services.approvals`). So `systemctl status`, `reg query`,
`launchctl list`, `tmux ls`, `git log --grep crontab`, `git log --grep="launcher answer"`
and a stop of any other unit never reach the judge.

It fails closed (`on_error = "deny"`): a judge that raises or overruns its bound refuses
the call, which then already looks like a turn-on, an approval aim or terminal typing; the
fix is the `moxi services` command.

`services.schedule-scripts` reads the other calls that may run a script file (`bash
setup.sh`, `./setup.sh`, `source x.sh`, `pwsh x.ps1`; `schedule.SCRIPT_MATCH`), and refuses
one whose script turns something on. A call the first pre-filter takes it passes unread, so
each call is judged once. Its pre-filter takes many ordinary calls, so it fails open
(`on_error = "allow"`): a judge that raises or overruns lets the call through.

`services.prompt-approval` reads Claude Code's `Bash`, `Monitor` and `PowerShell` calls of
the main loop whose text may turn a row on through `moxi services`
(`prompt_approval.MATCH`), with the turn's prompts, and records the approval a prompt the
operator typed to that session gives. It never refuses; a break refuses the call
(`on_error = "deny"`). It runs only while `prompt_approval.enabled` is on, or when turns'
`guards.run` names it.

`services.background-shell` adds advice after a Claude Code shell call marked to run
in the background. It runs by default and lets every call through. It says
`cloud_carried = False`, so it is not carried into a Claude Code cloud session. The
row is added only where turns has interface 19, which has that option; under an older
turns the other three guards load as today and this one is absent, since the older
`Guard` would refuse the unknown option and take the whole table with it.

The schedule and prompt-approval guards filter their call rows by the harnesses turns
knows at import. Turns' loader refuses a guard that names an unknown harness.

`SETTING_KEYS` beside `GUARDS` names, per guard, services' settings that can move its
verdict. The background-shell reminder has no services settings.

turns is reached through `moxi.modules.load`, since services installs it only as an extra;
turns' loader is the only importer of this module, so turns is there when it runs.
"""

from __future__ import annotations

import importlib

from moxi import modules

from . import prompt_approval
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
#: The prompt-approval guard's rows of its calls turns can register.
PROMPT_CALLS = {harness: tools for harness, tools in prompt_approval.CALLS.items()
                if harness in _TURNS_HARNESSES}
BACKGROUND_SHELL_NAME = "background-shell"


def background_shell_on(env) -> bool:
    """Turn on the reminder where turns supports it."""
    return modules.load("turns", interface=15).ok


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
    _turns.api.Guard(
        name=prompt_approval.NAME, calls=PROMPT_CALLS, who="main",
        match={"command": prompt_approval.MATCH}, match_flags="i",
        judge="moxi_services.prompt_approval:judge", wants=("prompts",), on_error="deny",
        deadline_ms=prompt_approval.DEADLINE_MS, switch=prompt_approval.SWITCH,
        doc="Record the operator's approval of a waiting timer or daemon when a prompt "
            "typed to this Claude session says approve and the request's code, so the "
            "agent's moxi services enable goes through. It refuses nothing."),
) + (
    # Only where turns has interface 19: an older `Guard` refuses `cloud_carried`.
    (_turns.api.Guard(
        name=BACKGROUND_SHELL_NAME, calls={"claude": ("Bash", "PowerShell")}, who="any",
        judge="moxi_services.background_shell:judge", on_error="allow",
        sessions="moxi_services.guards:background_shell_on", cloud_carried=False,
        doc="Tell an agent to register a background program with moxi services if "
            "it should keep running after the session ends."),)
    if modules.load("turns", interface=19).ok else ()
)

#: Each guard's settings of services' that can move its verdict, by its name.
SETTING_KEYS = {
    BACKGROUND_SHELL_NAME: (),
    NAME: (SWITCH,),
    SCRIPTS_NAME: (SWITCH,),
    prompt_approval.NAME: (prompt_approval.SWITCH,),
}

__all__ = [
    # keep-sorted start
    "GUARDS",
    "SETTING_KEYS",
    # keep-sorted end
]
