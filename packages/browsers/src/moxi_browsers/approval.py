"""The gate every person act goes through: the person's own command at their own terminal.

A person act (`PERSON_ACTS`: adding, retiring or clearing a profile, recording a network,
repairing the audit, opening a profile for the person, writing the shims, closing a
browser another session or the person has open) needs the person's approval of that one
act with its exact arguments. The person's own command at their own terminal is that
approval, and it acts at once.

`gate(argv)` asks it. `argv` is the command's words after `moxi browsers`, as the person
types them. The command is at the person's own terminal when the core's test,
`moxi.terminal.person()`, holds (a terminal on both standard streams, and no agent and
nothing Moxi started above the command) and turns finds no agent session above it
(`caller.find()`). Then `gate` returns the `records.Approval` the act's audit line keeps:
the command and `terminal:<host>@<UTC stamp>`. A command typed inside an agent's own
session, such as a `!` command, is that agent's. Without turns, or with no session found,
the core's test decides alone, so the person's own commands never need turns.

Any other caller, an unplaced one included, is refused: `gate` raises `Withheld`, whose
`code` is exit 3 (`moxi.exit.REFUSED`) and whose text says that nothing has changed and
gives the exact command for the person to run in a terminal window they opened
themselves. A real person whose terminal the test can't place is told the same. The
refusal is made in one place, `_withhold`, and the caller only shows it.

`person_act(argv, request=...)` is the gate a verb asks before it has read the act's
state: the person's own command is approved at once, as by `gate`, and an agent's is
`Pending` until the verb gives it the state (`Pending.settle`). Without `--request` an
agent's command then asks the person through the launcher (`requests.ask`) and changes
nothing: exit 75 with the request's id, or exit 75 with no id while another call is
still sending that request. With `--request ID` it reads the answer
(`requests.read`) and gives the yes, not yet used, as a `requests.Granted`, which the
verb uses under its mutexes. Where nothing can ask the person (no launcher, one too old,
no door), the refusal is `gate`'s own, with the reason. The person's own command reads
no request and needs neither the launcher nor comms.

`command_line(words)` is the line that runs `words` when pasted into this system's shell,
the core's `moxi.terminal.pasted_line`, and `gate` prints the command by it.

These checks guide agents that aren't trying to get around them; they don't stop a program
that sets out to pose as the person at a terminal.
"""

from __future__ import annotations

import socket
import sys
import time
from collections.abc import Callable, Sequence

from moxi import exit as exit_codes

from . import caller as caller_mod
from .records import Approval

#: The acts only the person may approve, by the verb word that starts each.
PERSON_ACTS = (
    "add",
    "clear",
    "close",
    "open",
    "record-network",
    "repair-audit",
    "retire",
    "shim",
)
#: The words the person types before a verb's own.
PROGRAM = ("moxi", "browsers")


class Withheld(Exception):
    """A person act refused because the person's own command didn't ask it. Nothing has
    changed. `code` is the command's exit code, `command` the line for the person to run,
    `caller` who asked (`caller.AgentSession` or `caller.Unplaced`)."""

    def __init__(self, text: str, *, code: int, command: str, caller):
        super().__init__(text)
        self.text = text
        self.code = code
        self.command = command
        self.caller = caller

    def show(self, stream=None) -> int:
        """Writes the refusal to `stream` (standard error by default); returns `code`."""
        print(self.text, file=sys.stderr if stream is None else stream)
        return self.code


def gate(argv: Sequence[str], *, person: Callable[[], bool] | None = None,
         find: Callable[[], object] | None = None, host: str | None = None,
         now: float | None = None) -> Approval:
    """The person's approval of the act `argv` names, or `Withheld` (module doc).

    `person` is the terminal test (default `moxi.terminal.person`), `find` the session
    lookup (default `caller.find`), `host` this computer's name and `now` the moment,
    each given in code by a test."""
    words = [str(word) for word in argv]
    if not words or words[0] not in PERSON_ACTS:
        raise ValueError(f"{words[:1]!r} is no person act")
    if person is None:
        from moxi import terminal

        person = terminal.person
    found = (caller_mod.find if find is None else find)()
    line = command_line([*PROGRAM, *words])
    if person() is not True or isinstance(found, caller_mod.AgentSession):
        raise _withhold(words, line, found)
    return Approval.at_terminal(line, socket.gethostname() if host is None else host,
                                time.time() if now is None else now)


class Pending:
    """A person act's approval before the verb has read its state: the person's own
    (`approved`), or an agent's refusal (`refusal`) that `settle` turns into a request or
    the yes to one."""

    def __init__(self, *, approved: Approval | None = None,
                 refusal: Withheld | None = None, request: str | None = None,
                 places=None):
        self.approved = approved
        self.refusal = refusal
        self.request = request
        self.places = places

    def settle(self, state):
        """The `requests.Ticket` the act goes ahead on for `state` (a `requests.State`,
        or a function that reads one, which the person's own command never calls): the
        person's own command's, or the yes to `--request ID`; else `Withheld` (module
        doc)."""
        from . import requests

        if self.approved is not None:
            return requests.Person(self.approved)
        state = state() if callable(state) else state
        if self.request is None:
            requests.ask(state, self.refusal, places=self.places)
        return requests.read(self.request, state, self.refusal, places=self.places)


def person_act(argv: Sequence[str], *, request: str | None = None, places=None,
               person: Callable[[], bool] | None = None,
               find: Callable[[], object] | None = None, host: str | None = None,
               now: float | None = None) -> Pending:
    """The act `argv` names, gated as `gate` gates it, to be settled once its state is
    read (module doc). `places` is where a request's refused lines go."""
    try:
        approved = gate(argv, person=person, find=find, host=host, now=now)
    except Withheld as exc:
        return Pending(refusal=exc, request=request, places=places)
    return Pending(approved=approved)


def _withhold(words: list[str], line: str, found) -> Withheld:
    """The refusal of a person act an agent or an unplaced caller asked."""
    if isinstance(found, caller_mod.AgentSession):
        who = (f"this command runs in {found.harness} session {found.session}, not at the "
               "person's own terminal")
    else:
        who = "Moxi can't tell this command is at the person's own terminal"
    return Withheld(f"moxi browsers: {words[0]} is the person's to approve, and {who}. "
                    "Nothing has changed.\n"
                    "The person runs it in a terminal window they opened themselves:\n"
                    f"  {line}",
                    code=exit_codes.REFUSED, command=line, caller=found)


def command_line(words: Sequence[str], *, windows: bool | None = None) -> str:
    """`words` as one line this system's shell runs as those words: the core's
    `moxi.terminal.pasted_line`. `windows` picks PowerShell's form over a POSIX shell's."""
    from moxi.terminal import pasted_line

    return pasted_line(words, windows=windows)


__all__ = [
    "PERSON_ACTS",
    "PROGRAM",
    "Pending",
    "Withheld",
    "command_line",
    "gate",
    "person_act",
]
