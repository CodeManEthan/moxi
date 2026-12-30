"""cloud's guard for turns: the trigger gate, `cloud.triggers`.

turns reads `GUARDS` from the `moxi.turns.guards` entry `cloud`, so the guard's id is
`cloud.triggers`. It covers Claude Code's `RemoteTrigger` and each harness's shell call
(Claude Code's `Bash` and `PowerShell`, Codex's `Bash`, OpenCode's `bash` and `shell`,
Pi's `bash` and `powershell`), the main loop's and every subagent's. A shell call is read
as PowerShell when it is Claude Code's `PowerShell`, Pi's `powershell` or Codex's `Bash`
on Windows, where Codex runs PowerShell, and as `sh` otherwise, Pi's `bash` included,
which runs a POSIX shell (Git Bash on Windows) (`shell_dialect`), as launcher's shell
guards read theirs.

The guard declares the rows of `CALLS` whose harness turns' guard table
(`moxi_turns.guards.HARNESSES`) lists when this module is imported (`DECLARED_CALLS`),
since turns' loader refuses a whole guard that names a harness it doesn't know. Pi's row
is declared only once turns' table lists Pi, and then judged with nothing more to change.
A call a Pi `codemode` script makes reaches the judge as the same call the model's would,
so it is judged as the model's is; the guard doesn't list `codemode` itself. It runs while cloud's switch `triggers_guard.round` is on, in a session
whose start found `triggers_guard.setup` on (`setup_on`), or when turns' `guards.run`
names it.

A guard's `match` reads each input field alone, and one guard covers both tools, so its
pre-filter is one regex any string of the input may meet (`MATCH`): `cloud` in any case
with any quotes, backslashes or backticks between its letters (`COMMAND_MATCH`), or a string with no
blank that is not a read action's or `create_webhook_trigger`'s name (`ACTION_MATCH`). A
`RemoteTrigger` `list` meets neither and never leaves the runner; every call that may
need judging meets one, an unknown action included. Of what it gets, `judge` passes,
from the call's input alone, a `RemoteTrigger` call the allow list passes
(`moxi_cloud.triggers.passes`: a read, a bodiless `run` or `update`, one whose body sets
only the fields it names) and a shell command with no `cloud` in it; only the rest import
`moxi_cloud.gate`, which reads cloud's settings, rounds and git. So a broken setting or a
missing rounds never stops a list, a disable or a bodiless run.

`SETTING_KEYS` names the settings of cloud that can move the guard's verdict, for the cloud
setup script and its seal (turns' `setting_keys`): `environment` and `loadout_repo`, which
the setup half compares a trigger with, and the two switches. The gate reads all of
cloud's settings at once (`moxi_cloud.settings.read`), only to check them; the `repos`
rows are a table of their own, not settings, and a row missing only makes the guard refuse
more.

The guard fails closed (`on_error = "deny"`): a judged call whose judge raises is refused
with a line naming `moxi doctor cloud`, and turns refuses one whose judge outruns its
bound.

turns is reached through `moxi.modules.load`, since cloud installs it only as an extra;
turns' loader is the only importer of this module, so turns is there when it runs.
"""

from __future__ import annotations

import importlib
import logging
import re
import sys
from collections.abc import Mapping

from moxi import modules

from . import triggers
from .settings import ROUND_SWITCH, SETUP_SWITCH

log = logging.getLogger(__name__)

_turns = modules.load("turns")
if not _turns.ok or _turns.api is None:
    raise ImportError(f"cloud's guards need turns, which is {_turns.state}")

#: The guard's name; turns gives it the id `cloud.triggers`.
NAME = "triggers"
#: Claude Code's tool that makes and fires scheduled cloud tasks.
TRIGGER_TOOL = "RemoteTrigger"
#: Claude Code's shell call that runs PowerShell.
POWERSHELL_TOOL = "PowerShell"
#: Pi's shell call that runs PowerShell.
PI_POWERSHELL_TOOL = "powershell"
#: The calls the guard covers, per harness.
CALLS = {"claude": ("Bash", POWERSHELL_TOOL, TRIGGER_TOOL), "codex": ("Bash",),
         "opencode": ("bash", "shell"), "pi": ("bash", PI_POWERSHELL_TOOL)}
#: The harnesses turns' guards may name, as turns says at import.
_TURNS_HARNESSES = importlib.import_module("moxi_turns.guards").HARNESSES
#: The rows of `CALLS` turns can register.
DECLARED_CALLS = {harness: tools for harness, tools in CALLS.items()
                  if harness in _TURNS_HARNESSES}
#: The platform, as `sys.platform` names it, where Codex's shell call runs PowerShell.
WINDOWS = "win32"
#: The pre-filter's halves: a shell command that names cloud, and a word that is no read
#: action's name; `MATCH` joins them.
COMMAND_MATCH = r"""[cC][\\'"`]*[lL][\\'"`]*[oO][\\'"`]*[uU][\\'"`]*[dD]"""
ACTION_MATCH = ("^(?!(?:" + "|".join(triggers.READ_ACTIONS + triggers.FIRE_ACTIONS)
                + r")$)\S+$")
MATCH = f"{COMMAND_MATCH}|{ACTION_MATCH}"
#: The judge's bound, in milliseconds; turns clamps it to its guards.max_wait_ms.
DEADLINE_MS = 3000
#: Where a judge that broke sends the reader.
DOCTOR = "moxi doctor cloud"

_COMMAND = re.compile(COMMAND_MATCH)


def judge(call):
    """turns' judge: None to let the call run, or a refusal (see the module's docs)."""
    tool_input = call.input if isinstance(call.input, Mapping) else {}
    env = dict(call.env) or None
    if call.tool == TRIGGER_TOOL:
        action, body = tool_input.get("action"), tool_input.get("body")
        if triggers.passes(action, body):
            return None
        return _judged(lambda gate: gate.judge_trigger(action, body,
                                                       session=call.session_id, env=env))
    command = tool_input.get("command")
    if not isinstance(command, str) or _COMMAND.search(command) is None:
        return None
    dialect = shell_dialect(call.harness, call.tool)
    return _judged(lambda gate: gate.judge_shell(command, call.cwd, dialect=dialect,
                                                 session=call.session_id, env=env))


def shell_dialect(harness: str, tool: str, *, system: str | None = None) -> str:
    """The dialect turns' shell reader reads a shell call in: `powershell` for Claude
    Code's `PowerShell`, for Pi's `powershell` and for Codex's `Bash` on Windows, `sh`
    otherwise. `system` is the platform as `sys.platform` names it, this one's when
    None."""
    system = system or sys.platform
    if (tool == POWERSHELL_TOOL or (harness == "pi" and tool == PI_POWERSHELL_TOOL)
            or (harness == "codex" and system == WINDOWS)):
        return "powershell"
    return "sh"


def _judged(judging):
    try:
        from . import gate

        said = judging(gate)
    except Exception as exc:  # noqa: BLE001 - the gate fails closed, by design
        log.warning("cloud.triggers could not judge a call: %s: %s", type(exc).__name__,
                    exc)
        return _turns.api.Deny(
            f"refused ({triggers.GUARD_ID}): the guard could not judge this call "
            f"({type(exc).__name__}: {exc}), and it refuses what it can't judge; run "
            f"{DOCTOR} to see what is wrong.")
    return None if said is None else _turns.api.Deny(said)


def setup_on(env: Mapping[str, str]) -> bool:
    """turns' `sessions` function: True when cloud's `triggers_guard.setup` is on."""
    from . import settings

    return settings.read(env).triggers_setup


GUARDS = (
    _turns.api.Guard(
        name=NAME, calls=DECLARED_CALLS, who="any",
        match={"*": MATCH}, judge="moxi_cloud.guards:judge",
        on_error="deny", deadline_ms=DEADLINE_MS, switch=ROUND_SWITCH,
        sessions="moxi_cloud.guards:setup_on",
        doc="Refuse a cloud task that would change a repository unless its brief names an "
            "open, commissioned build of a round, and, with the setup half on, a trigger "
            "without the named environment or the loadout repo."),
)

#: The settings of cloud that can move each guard's verdict, through its switch, its
#: `sessions` function or its judge, by the guard's name.
SETTING_KEYS = {
    NAME: ("environment", "loadout_repo", ROUND_SWITCH, SETUP_SWITCH),
}

__all__ = ["ACTION_MATCH", "CALLS", "COMMAND_MATCH", "DEADLINE_MS", "DECLARED_CALLS",
           "GUARDS", "MATCH",
           "NAME", "POWERSHELL_TOOL", "SETTING_KEYS", "TRIGGER_TOOL", "WINDOWS", "judge",
           "setup_on", "shell_dialect"]
