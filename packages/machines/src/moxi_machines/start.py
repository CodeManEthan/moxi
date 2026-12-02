"""The start line: what every session started here reads about the user's machines.

turns asks `answer(event)` at each session start, resume, clear and compaction, while
`machines` is on its `start.order` (the row is in `moxi_machines.listeners`). It reads the
record and nothing else: whether a machine answers now is `moxi machines check`'s to say.

The line is one paragraph, then one line per machine, so a cut at a line break drops
machines from the end and never a sentence of the paragraph. The paragraph names this
machine's system, says which checks go to a test machine over ssh (only a check that
needs another system, or one asked to run off this machine), that only a step needing the
person is "user required", and that a check waits for a machine only when it doesn't
answer. The machines follow, test machines reached by ssh first, each group in the
record's order, at most `MOST_LISTED`.

With no machine recorded there is no line (None), so a user with none pays nothing. A
record that can't be read is said in one line.
"""

from __future__ import annotations

import platform
from collections.abc import Mapping

#: The most machines the line lists; past that, one line counts the rest.
MOST_LISTED = 12
OPENING = "Your machines (moxi machines list)."
USER_REQUIRED = ('Mark a step "user required" only if it needs the person, such as a '
                 "desktop sign-in or a password typed at the machine.")
WAIT = ("Record a check as waiting for a machine only when that machine doesn't answer "
        "(moxi machines check NAME), and say so in the wait.")
NO_TEST = ("None is a test machine reached from here (role test), so run nothing there "
           "unless the user asks.")
#: Each system's name in the line, in the order the check sentence names them.
SYSTEMS = {"linux": "Linux", "macos": "macOS", "windows": "Windows"}
_PLATFORMS = {"Linux": "linux", "Darwin": "macos", "Windows": "windows"}


def here_system() -> str:
    """This machine's system as the line names it: Linux, macOS, Windows, or the name the
    platform gives."""
    name = platform.system()
    return SYSTEMS.get(_PLATFORMS.get(name, ""), name or "an unknown system")


def _either(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]


def check_sentence(here: str, test_systems: set[str]) -> str | None:
    """The sentence that sends a check to a test machine, for this machine's system `here`
    (as `here_system` names it) and the systems of the test machines reached by ssh (as
    the record names them), or None when there is none."""
    others = [SYSTEMS[s] for s in SYSTEMS if s in test_systems and SYSTEMS[s] != here]
    same = any(SYSTEMS[s] == here for s in test_systems)
    clauses = []
    if others:
        where = (f"a {others[0]} test machine below" if len(others) == 1
                 else "a test machine of that system below")
        clauses.append(f"a check that needs {_either(others)} runs on {where}")
    if same:
        clauses.append(f"a {here} check asked to run off this machine runs on a {here} "
                       "test machine below")
    if not clauses:
        return None
    text = ", and ".join(clauses)
    return f"{text[0].upper()}{text[1:]}: run it there over ssh yourself."


def machine_line(machine) -> str:
    """One machine's line: `- <name> (<system>[, <shell>][, <paths>][, test][, roles
    <other roles>]): <its ssh command, or not reached from here>`."""
    from . import record

    parts = [SYSTEMS[machine.os]]
    if machine.shell == record.POWERSHELL:
        parts.append("PowerShell")
    elif machine.shell == record.CMD:
        parts.append("cmd")
    elif machine.shell == record.POSIX and machine.os == record.WINDOWS:
        parts.append("POSIX shell")
    if machine.path_form is not None:
        parts.append("Windows paths" if machine.path_form == "windows" else "POSIX paths")
    if machine.is_test:
        parts.append("test")
    others = [role for role in machine.roles if role != record.TEST]
    if others:
        parts.append("roles " + " ".join(others))
    reach = record.command_line(machine) or "not reached from here"
    return f"- {machine.name} ({', '.join(parts)}): {reach}"


def text(machines, here: str | None = None) -> str | None:
    """The line for `machines`, read on a machine whose system is `here` (this one's when
    None); None for no machines."""
    if not machines:
        return None
    here = here or here_system()
    tests = [m for m in machines if m.is_test and m.by_ssh]
    sentences = [OPENING, f"This machine runs {here}."]
    sent = check_sentence(here, {m.os for m in tests}) if tests else None
    if sent is None:
        sentences.append(NO_TEST)
    else:
        sentences += [sent, USER_REQUIRED, WAIT]
    ordered = tests + [m for m in machines if m not in tests]
    lines = [" ".join(sentences)]
    lines += [machine_line(m) for m in ordered[:MOST_LISTED]]
    if len(ordered) > MOST_LISTED:
        lines.append(f"- and {len(ordered) - MOST_LISTED} more (moxi machines list)")
    return "\n".join(lines)


def start_line(env: Mapping[str, str] | None = None) -> str | None:
    """The start line for the record in `env`'s config root (this process's when None)."""
    from . import record, settings

    try:
        machines = settings.read(env)
    except record.RecordError as exc:
        return (f"Your machines record can't be read ({exc.problem}); moxi config "
                "machines check names the fix.")
    return text(machines)


def answer(event) -> str | None:
    """turns' `start` row: the start line, read in the session's environment."""
    return start_line(getattr(event, "env", None) or None)


__all__ = ["MOST_LISTED", "OPENING", "USER_REQUIRED", "WAIT", "NO_TEST", "SYSTEMS",
           "here_system", "check_sentence", "machine_line", "text", "start_line", "answer"]
