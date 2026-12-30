"""The queue-foreground guard (`launcher.queue-foreground`): a queue session asks for no
background work, since it ends when its turn ends and that work dies with it.

A queued run is headless: its session ends when its turn ends, and every shell, Monitor
or subagent it still runs ends with it, its result lost. So in a session the queue
started, the guard refuses the calls that would start such work, each with a sentence
saying what to do instead.

**What it covers.** Claude Code's `Bash`, `PowerShell`, `Monitor`, `Agent` and `Task`,
on the main loop and in subagents (`CALLS`). It refuses:

- `Bash` or `PowerShell` with `run_in_background` true (`SHELL`);
- every `Monitor` (`MONITOR`);
- `Agent` or `Task` unless `run_in_background` is false (`SUBAGENT`): Claude Code runs
  a subagent in the background when the field is left out. This assumes a Claude Code
  whose subagent tool takes the field, as 2.1.337 does; on a build whose tool lacks it,
  every subagent call is refused, and the model can't set it.

Anything else passes. Codex's shell call has no background flag, so Codex is not
covered. Nor are other ways to start work a headless run loses: Claude Code's
`Workflow` tool, a `Skill` that runs in a background subagent, an `Agent` with
`isolation: "remote"`, and a shell's own `&`, `nohup` or `setsid` inside a foreground
command. The queue's end-of-job worktree read (`tick.settle`) catches what they leave
uncommitted.

**On** only in a session whose environment holds `QUEUE_JOB_ENV`, the stamp every
headless queue run carries, and where the launcher's setting `foreground_guard.enabled`
doesn't read false (`on_for`); an unreadable setting leaves it on. Both are read at the
session's start, so a change takes effect from each session's next start. The judge
also requires the stamp in the call's environment, so naming the guard on turns'
`guards.run` turns it on nowhere else. A judge that breaks or runs late lets the call
through (`on_error = "allow"`).

Importing this module imports the standard library only; turns and the launcher's
settings load at the first call that needs them.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

#: The guard's name in the launcher's `GUARDS`, its id, and the setting that turns it off.
NAME = "queue-foreground"
GUARD_ID = f"launcher.{NAME}"
SETTING = "foreground_guard.enabled"
#: The stamp a headless queue run carries: its job id.
QUEUE_JOB_ENV = "MOXI_LAUNCHER_QUEUE_JOB"
#: The tools it covers, per harness.
CALLS = {"claude": ("Agent", "Bash", "Monitor", "PowerShell", "Task")}
#: The judge's bound, in milliseconds (clamped to turns' `guards.max_wait_ms`).
DEADLINE_MS = 1000

_SHELLS = frozenset({"Bash", "PowerShell"})
_SUBAGENTS = frozenset({"Agent", "Task"})
_FIELD = "run_in_background"

SHELL = ("This queue session ends when its turn ends, and a background shell dies with "
         "it. Run the command in the foreground: give it a longer timeout, or split a "
         "long run into shorter ones, and wait for its result.")
MONITOR = ("This queue session ends when its turn ends, and a Monitor dies with it. To "
           "wait for a command the harness moved to the background, poll its output file "
           "in a foreground call with a long timeout: a loop that looks for the command's "
           "last line in the file, waits a few seconds and looks again. Don't end your "
           "turn until it has finished.")
SUBAGENT = ("This queue session ends when its turn ends, and a background subagent dies "
            "with it. Start the subagent with run_in_background set to false and wait "
            "for its answer.")


def on_for(env: Mapping[str, str]) -> bool:
    """turns' `sessions` function: whether the guard runs in a session started with `env`.
    True when `env` holds the queue-job stamp and `foreground_guard.enabled` isn't false;
    a setting that can't be read leaves it on."""
    if not (env or {}).get(QUEUE_JOB_ENV):
        return False
    try:
        from . import settings

        return settings.unchecked()[SETTING] is not False
    except Exception:  # noqa: BLE001 - an unreadable config leaves the shipped default
        return True


def judge(call: Any) -> Any:
    """turns' judge for `launcher.queue-foreground`: None, or turns' `Deny(reason)`."""
    reason = decide(call)
    if reason is None:
        return None
    from moxi import modules

    return modules.load("turns").api.Deny(reason)


def decide(call: Any) -> str | None:
    """The refusal for `call`, or None to let it run. A call outside a queue session (no
    stamp in its environment) always runs."""
    tool = getattr(call, "tool", None)
    if tool not in CALLS.get(getattr(call, "harness", None), ()):
        return None
    if not (getattr(call, "env", None) or {}).get(QUEUE_JOB_ENV):
        return None
    tool_input = getattr(call, "input", None)
    flag = _flag(tool_input.get(_FIELD)) if isinstance(tool_input, Mapping) else None
    if tool in _SHELLS:
        return SHELL if flag is True else None
    if tool in _SUBAGENTS:
        return None if flag is False else SUBAGENT
    return MONITOR


def _flag(value: object) -> bool | None:
    """`run_in_background` as a bool: a JSON bool, or the words true and false in any
    case; None for anything else, a missing field included."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in ("true", "false"):
        return value.strip().lower() == "true"
    return None


__all__ = ["CALLS", "DEADLINE_MS", "GUARD_ID", "MONITOR", "NAME", "QUEUE_JOB_ENV",
           "SETTING", "SHELL", "SUBAGENT", "decide", "judge", "on_for"]
