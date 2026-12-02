"""The declare check: an agent's `moxi launcher run`, or `moxi launcher queue add` of an
agent job, with no `--declaration` is refused, and the refusal names the step that gives
one, `moxi launcher declare`. It is made in two places, each on only where the launcher's
setting `declare_guard.enabled` is true, and each lets every launch through where comms is
not installed (`identity.asks` reads it absent): there a launch takes no name but a seat's.

**In the verbs** (`refuse_undeclared`). `run` (in the CLI, before it builds its request)
and `queue add` of an agent job (in `queue.add`, once it knows the job is no command job,
`--again` of a command job included) refuse, writing nothing, when they carry no
`--declaration` and the process was started by an agent: its start environment holds one
of the harness table's tool marks (`CLAUDECODE`, `CODEX_THREAD_ID` and the rest), read by
the core's reader of them (`moxi.terminal.Run`). That covers a launch however the agent
runs it: typed, through a variable or a substitution, or from a script file. A process
with no mark (your own terminal, the queue's timer) is never refused. The check is made by
those two verbs alone: a launch the launcher makes itself (the queue's tick, a relaunch,
keep-warm, a recycle, a resume, a fork, a fired child, the page) calls `api.launch` and
never meets it, and `--help` stops in the parser first. A command job (`queue add
--command`) launches no agent and needs no declaration.

**The turns guard** (`launcher.declare`) refuses the same launch earlier, before an
agent's shell call runs, so the call that would be refused never starts.

**What the guard covers.** Claude Code's `Bash` and `PowerShell` tools and Codex's `Bash`, on the
main loop and in subagents, as the wake guard does. turns' case-blind pre-filter (`MATCH`)
passes only a command holding the word `launcher`, so other calls never reach the judge.

**Which commands it reads** (`launch_without_declaration`). turns' shell reader reads the
command, as PowerShell for Claude's `PowerShell` tool and Codex's `Bash` on Windows and as
`sh` otherwise. Every command `read_shell` gives is read from its command word
(`command_word_index`), and so is the text of each substitution in it and each script it
hands a shell (`shell_scripts`), three shells deep at most, as the wake guard reads them.
A command is a launch when its words from the command word are `moxi launcher run` or
`moxi launcher queue add` (a queued launch), or the launcher's shortcut `launcher run` or
`launcher queue add`, the program's last path part read case-blind and
without `.exe` or `.cmd`. A launch passes when a word before `--` is `--help` or `-h`,
`--declaration` followed by a word, or `--declaration=` with a value; a queued one passes
too when a word before `--` is `--command` (a command job). What the reader doesn't read
(a value, `eval`, a script file, a program its tables don't name) goes through to the
verbs, which check it themselves.

turns reads the setting through the guard's `switch` at the endpoint's start and at each
session's start. A judge that breaks or runs late lets the call through
(`on_error = "allow"`).

Importing this module imports only the standard library and `moxi_launcher.wake`, which
does too; turns, comms and the launcher's other modules load at the first call that needs
them.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from .wake import CALLS, SCRIPT_DEPTH, WINDOWS, _command_words, _subs, _turns

#: The guard's name in the launcher's `GUARDS`, its id, and the setting that turns it on.
NAME = "declare"
GUARD_ID = f"launcher.{NAME}"
SETTING = "declare_guard.enabled"
#: turns' pre-filter, read case-blind: the word `launcher` somewhere in the command.
MATCH = {"command": "launcher"}
#: The judge's bound, in milliseconds (clamped to turns' `guards.max_wait_ms`).
DEADLINE_MS = 2000
#: The flag a launch carries its declaration on.
FLAG = "--declaration"

#: The words a refused call reads.
REFUSAL = (
    "This launch has no --declaration, so it did not run. Before an agent launches "
    "another agent, run `moxi launcher declare NAME --owner OWNER --kind lead|one-off`. "
    "NAME is the name this launch takes; OWNER is the agent that already owns the work, "
    "or none. Read what it prints, then run this launch again with `--declaration ID`, "
    "the ID it gives.")

_POWERSHELL_TOOLS = frozenset({"PowerShell"})
_HELP = frozenset({"--help", "-h"})
#: The `queue add` flag that makes a command job, which launches no agent.
_COMMAND = "--command"
_SUFFIXES = (".exe", ".cmd")
#: Tells `decide` to read comms' API itself.
_LOOK: Any = object()


def judge(call: Any) -> Any:
    """turns' judge for `launcher.declare`: None, or turns' `Deny(reason)`."""
    reason = decide(call)
    if reason is None:
        return None
    from moxi import modules

    return modules.load("turns").api.Deny(reason)


def decide(call: Any, *, comms: Any = _LOOK, system: str | None = None) -> str | None:
    """The refusal for `call`, or None to let it run. `comms` is comms' API, or None for
    none; it is read when left out, and only for a call that would be refused. `system`
    is the platform as `sys.platform` names it, this one's when None."""
    import sys

    tool, harness = getattr(call, "tool", None), getattr(call, "harness", None)
    if tool not in CALLS.get(harness, ()):
        return None
    tool_input = getattr(call, "input", None) or {}
    command = tool_input.get("command") if isinstance(tool_input, Mapping) else None
    if not isinstance(command, str):
        return None
    system = system or sys.platform
    powershell = tool in _POWERSHELL_TOOLS or (harness == "codex" and system == WINDOWS)
    if not launch_without_declaration(command, powershell=powershell):
        return None
    from . import identity

    if comms is _LOOK:
        from . import presets

        comms = presets.comms_api()
    return REFUSAL if identity.asks(comms) else None


def launch_without_declaration(command: str, *, powershell: bool = False) -> bool:
    """Whether `command`, read as PowerShell with `powershell` and as `sh` otherwise,
    runs a launch that carries no declaration and asks for no help."""
    return _read(command, "powershell" if powershell else "sh", SCRIPT_DEPTH)


def _read(text: str, dialect: str, depth: int) -> bool:
    turns = _turns()
    if turns is None:
        return False
    shell = turns.read_shell(text, dialect=dialect)
    scripts = turns.shell_scripts(shell, dialect=dialect) if depth > 0 else ()
    for index, command in enumerate(shell.commands):
        if _bare_launch(_command_words(command, dialect)):
            return True
        if any(_read(sub, dialect, depth) for sub in _subs(command)):
            return True
        if any(_read(script.text, script.dialect, depth - 1)
               for script in scripts if script.command_index == index):
            return True
    return False


def _bare_launch(words: Sequence[Any]) -> bool:
    """Whether `words`, a command's words from its command word on, run a launch or queue
    one with no declaration and no ask for help."""
    if not words or any(word.is_sub for word in words[:3]):
        return False
    program = _program(words[0].text)
    texts = [word.text for word in words]
    queued = False
    if program == "moxi" and texts[1:3] == ["launcher", "run"]:
        rest = words[3:]
    elif program == "moxi" and texts[1:4] == ["launcher", "queue", "add"]:
        rest, queued = words[4:], True
    elif program == "launcher" and texts[1:2] == ["run"]:
        rest = words[2:]
    elif program == "launcher" and texts[1:3] == ["queue", "add"]:
        rest, queued = words[3:], True
    else:
        return False
    for i, word in enumerate(rest):
        text = word.text
        if word.is_sub:
            continue
        if text == "--":
            break
        if text in _HELP or (queued and text == _COMMAND):
            return False
        if text == FLAG and i + 1 < len(rest):
            return False
        if text.startswith(FLAG + "=") and len(text) > len(FLAG) + 1:
            return False
    return True


def refuse_undeclared(declaration: str | None, *, marks: Sequence[str] | None = None,
                      enabled: bool | None = None, comms: Any = _LOOK) -> None:
    """Raise `declare.Undeclared`, the verbs' refusal, when a launch carries no
    `declaration`, the caller is an agent, the setting is on and comms is installed (module
    doc). `marks` are the harness table's tool marks the caller's start environment holds,
    `enabled` the setting's value and `comms` comms' API, or None for none; each is read
    when left out, and only when the ones before it have not let the launch through."""
    if declaration is not None:
        return
    marks = agent_marks() if marks is None else marks
    if not marks:
        return
    if enabled is None:
        from . import settings

        enabled = settings.current()[SETTING] is True
    if not enabled:
        return
    from . import identity

    if comms is _LOOK:
        from . import presets

        comms = presets.comms_api()
    if identity.asks(comms):
        from . import declare

        raise declare.Undeclared()


def agent_marks() -> tuple[str, ...]:
    """The harness table's tool marks this process's start environment holds (none: no
    agent started it), as the core's terminal walk reads them."""
    from moxi import terminal

    return terminal.Run.here().tool_marks


def _program(text: str) -> str:
    """A command word's program: its last path part across `/` and `\\`, in lower case,
    without `.exe` or `.cmd`."""
    name = text.replace("\\", "/").rsplit("/", 1)[-1].lower()
    for suffix in _SUFFIXES:
        if name.endswith(suffix):
            return name[: -len(suffix)]
    return name


__all__ = ["CALLS", "DEADLINE_MS", "FLAG", "GUARD_ID", "MATCH", "NAME", "REFUSAL",
           "SETTING", "agent_marks", "decide", "judge", "launch_without_declaration",
           "refuse_undeclared"]
