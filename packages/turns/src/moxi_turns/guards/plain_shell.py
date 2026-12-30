"""The plain-shell check: a Codex that Moxi started may not open a plain shell.

Codex can open a program in a live terminal and take text typed into it later, which no
guard sees. With a shell-command guard on, the guard runner ends Codex's table with this
check's entry (`guards.run`), so a shell call that opens a plain shell, one that would read
what is typed, is refused before it runs, and the agent reads `REFUSAL`. Everything else
runs as the other guards decide, a program that needs a terminal included.

The check judges only where Moxi started the Codex: where `LAUNCHER_REQUEST_ENV` is set in
the environment the guards run in. What a plain shell is: `guards.shell.opens_plain_shell`,
read in the dialect the kill guard reads Codex's calls in (`guards.shell.call_dialects`).
"""

from __future__ import annotations

import sys
from collections.abc import Mapping

from . import Deny, _kill_match
from .shell import call_dialects, opens_plain_shell

#: The check's id in a table, and its name.
GUARD_ID = "turns.plain-shell"
NAME = "plain-shell"
#: What turned the check on, as its entry's `by` says.
BY = "launcher"
#: The launcher's stamp on every session it starts: the request id of its launch.
LAUNCHER_REQUEST_ENV = "MOXI_LAUNCHER_REQUEST"  # noqa: MX2 -- the launcher is optional; a guard reads its stamp without importing it
#: How long the judge may take, held under `guards.max_wait_ms`.
DEADLINE_MS = 2000
#: The judge, as a guard names it.
JUDGE = "moxi_turns.guards.plain_shell:judge"
#: The refusal. Codex adds its own full stop after it.
REFUSAL = ("Refused before it ran (turns plain-shell check). This opens a plain shell, and "
           "no guard sees what is typed into one. Run each command directly instead. "
           "Programs that need a terminal, such as python3 or a debugger, still open in one")
#: The command words the check's `match` looks for: each shell, each tool that opens the
#: user's shell, and the variable naming the user's shell.
MATCH_WORDS = ("ash", "bash", "cmd", "csh", "dash", "doas", "fish", "ksh", "mksh",
               "powershell", "pwsh", "sh", "shell", "su", "sudo", "tcsh", "wsl", "zsh")
#: The entry's pre-filter on `command`: one of `MATCH_WORDS` as a word, read as the kill
#: guard's pre-filter reads its words, in any case. It passes every command the judge
#: could refuse, so a command that names no shell isn't sent to the judge.
MATCH = _kill_match(MATCH_WORDS)


def stamped(env: Mapping[str, str]) -> bool:
    """Whether `env` carries the launcher's stamp, not blank."""
    value = env.get(LAUNCHER_REQUEST_ENV)
    return isinstance(value, str) and bool(value.strip())


def decide(call: object, *, system: str | None = None) -> str | None:
    """`REFUSAL` when `call`'s command opens a plain shell, else None. `system` is
    `sys.platform`'s form, this machine's when None."""
    tool_input = getattr(call, "input", None)
    text = tool_input.get("command") if isinstance(tool_input, Mapping) else None
    if not isinstance(text, str):
        return None
    for dialect in call_dialects(call, system or sys.platform):
        if opens_plain_shell(text, dialect=dialect):
            return REFUSAL
    return None


def judge(call: object):
    """The check's judge: a `Deny` with `REFUSAL`, or None."""
    reason = decide(call)
    return None if reason is None else Deny(reason)


__all__ = ["BY", "DEADLINE_MS", "GUARD_ID", "JUDGE", "LAUNCHER_REQUEST_ENV", "MATCH",
           "MATCH_WORDS", "NAME", "REFUSAL", "decide", "judge", "stamped"]
