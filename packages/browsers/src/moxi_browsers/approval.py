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

`command_line(words)` is the line that runs `words` when pasted into this system's shell,
and `gate` prints the command by it: on Linux and macOS a POSIX shell's, on Windows
PowerShell's, the shell Windows Terminal opens. There each word that isn't plain is in
single quotes, inside which PowerShell reads nothing but a quote, so a quote (or a
typographic one, which PowerShell reads as a quote too) is doubled. Windows PowerShell 5.1
hands a program a double quote, an empty word, a trailing backslash in a word with a space
in it, or the word `--%` (quoted or not) differently from PowerShell 7.3 and later, so a
line holding one of those runs in a block that sets `$PSNativeCommandArgumentPassing` to
`Legacy`, the way 5.1 passes words, and gives each such word already in the program's own
quoting, which the old way passes on as it is. The setting lasts only inside the block. A
line after PowerShell's stop-parsing word `--%` isn't used: PowerShell 7 splits its text
at spaces whatever its quotes say. One word still reads back the same in PowerShell 7 only:
one with a space after an odd number of double quotes that each come right after a
backslash, since 5.1 counts those quotes where 7 doesn't.

These checks guide agents that aren't trying to get around them; they don't stop a program
that sets out to pose as the person at a terminal.
"""

from __future__ import annotations

import re
import shlex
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

#: A word PowerShell passes on as it is written, outside quotes. One that starts with `-`
#: keeps to letters, digits and `-`, since Windows PowerShell 5.1 splits `-a.b` and
#: `-a:b` in two.
_PS_PLAIN = re.compile(r"-[A-Za-z0-9-]*|[A-Za-z0-9_./:\\=+][A-Za-z0-9_./:\\=+-]*")
#: The quotes PowerShell ends a single-quoted string at: `'` and the typographic ones.
_PS_QUOTES = "'\u2018\u2019\u201a\u201b"
#: The opening of a block in which PowerShell passes words to a program the way Windows
#: PowerShell 5.1 does; the setting ends with the block.
_PS_LEGACY = "& { $PSNativeCommandArgumentPassing = 'Legacy'; "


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
    """`words` as one line this system's shell runs as those words (module doc).
    `windows` picks PowerShell's form over a POSIX shell's; by default this system's."""
    words = [str(word) for word in words]
    if not (sys.platform == "win32" if windows is None else windows):
        return " ".join(_posix_word(word) for word in words)
    program, rest = words[0], words[1:]
    head = program if _PS_PLAIN.fullmatch(program) else f"& {_ps_quote(program)}"
    if not any(_legacy_differs(word) for word in rest):
        return " ".join([head, *(word if _PS_PLAIN.fullmatch(word) else _ps_quote(word)
                                 for word in rest)])
    body = " ".join([head, *(word if _PS_PLAIN.fullmatch(word)
                             else _ps_quote(_windows_word(word)) for word in rest)])
    return f"{_PS_LEGACY}{body} }}"


def _posix_word(word: str) -> str:
    """One word for a POSIX shell; a leading `=`, which zsh expands, is quoted too."""
    return f"'{word}'" if word.startswith("=") else shlex.quote(word)


def _ps_quote(word: str) -> str:
    """`word` as one PowerShell single-quoted string: each quote doubled."""
    return "'" + "".join(c * 2 if c in _PS_QUOTES else c for c in word) + "'"


def _windows_word(word: str) -> str:
    """`word` in double quotes as a Windows program reads its command line, written so that
    PowerShell's old way passes it on as it is. A quote is doubled, which Windows PowerShell
    5.1 and PowerShell 7 both count as two quotes; one right after a backslash is escaped
    instead, with the backslashes before it, and so are backslashes before the closing
    quote."""
    out, slashes = ['"'], 0
    for char in word:
        if char == "\\":
            slashes += 1
            continue
        if char == '"':
            out.append("\\" * (slashes * 2 + 1) + '"' if slashes else '""')
        else:
            out.append("\\" * slashes + char)
        slashes = 0
    out.append("\\" * (slashes * 2) + '"')
    return "".join(out)


def _legacy_differs(word: str) -> bool:
    """Whether Windows PowerShell 5.1 hands a program `word` other than PowerShell 7.3
    does: a double quote, an empty word, a trailing backslash in a spaced word, `--%`."""
    return ('"' in word or word in ("", "--%")
            or (word.endswith("\\") and re.search(r"\s", word) is not None))


__all__ = [
    "PERSON_ACTS",
    "PROGRAM",
    "Withheld",
    "command_line",
    "gate",
]
