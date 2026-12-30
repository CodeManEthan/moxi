"""The line a person pastes into this system's shell to run a list of words.

`pasted_line(words)` is one line that runs `words`, each reaching the program as it is,
when the person pastes it into a shell: on Linux and macOS a POSIX shell's (sh, bash, zsh
or dash), on Windows PowerShell's, the shell Windows Terminal opens. It is what a refusal
prints for the person to run themselves; `windows` picks PowerShell's form over a POSIX
shell's, by default this system's. An empty list of words has no line: `ValueError`.

For a POSIX shell each word is `shlex.quote`d, and one that starts with `=`, which zsh
expands to a program's path, is in single quotes too.

For PowerShell each word that isn't plain is in single quotes, inside which PowerShell
reads nothing but a quote, so a quote (or a typographic one, which PowerShell reads as a
quote too) is doubled. A word that starts with `-` is plain only with letters, digits and
`-`, since Windows PowerShell 5.1 splits `-a.b` and `-a:b` in two. Windows PowerShell 5.1
hands a program a double quote, an empty word, a trailing backslash in a word with a space
in it, or the word `--%` (quoted or not) differently from PowerShell 7.3 and later, so a
line holding one of those runs in a block that sets `$PSNativeCommandArgumentPassing` to
`Legacy`, the way 5.1 passes words, and gives each such word already in the program's own
quoting, which the old way passes on as it is. The setting lasts only inside the block. A
line after PowerShell's stop-parsing word `--%` isn't used: PowerShell 7 splits its text
at spaces whatever its quotes say.

One word still reads back the same in PowerShell 7 only: one with a space after an odd
number of double quotes that each come right after a backslash. The old way puts quotes of
its own around a word with a space after an even number of double quotes, and 5.1 counts
every quote where 7 skips one right after a backslash. A backslash followed by a quote
can't be written for a program without such a quote, so the two counts differ there
whatever the form: written as `\\"`, as here, 5.1 adds its quotes; written as two
backslashes and two quotes, 7 does.
"""

from __future__ import annotations

import re
import shlex
import sys
from collections.abc import Sequence

#: A word PowerShell passes on as it is written, outside quotes. One that starts with `-`
#: keeps to letters, digits and `-`, since Windows PowerShell 5.1 splits `-a.b` and
#: `-a:b` in two.
_PS_PLAIN = re.compile(r"-[A-Za-z0-9-]*|[A-Za-z0-9_./:\\=+][A-Za-z0-9_./:\\=+-]*")
#: A program PowerShell runs as written, as a line's first word: one that starts with a
#: letter or `_`, which PowerShell reads as a command's name, never a number or operator.
_PS_PROGRAM = re.compile(r"[A-Za-z_][A-Za-z0-9_./\\-]*")
#: The quotes PowerShell ends a single-quoted string at: `'` and the typographic ones.
_PS_QUOTES = "'\u2018\u2019\u201a\u201b"
#: The opening of a block in which PowerShell passes words to a program the way Windows
#: PowerShell 5.1 does; the setting ends with the block.
_PS_LEGACY = "& { $PSNativeCommandArgumentPassing = 'Legacy'; "


def pasted_line(words: Sequence[str], *, windows: bool | None = None) -> str:
    """`words` as one line this system's shell runs as those words (module doc).
    `windows` picks PowerShell's form over a POSIX shell's; by default this system's."""
    words = [str(word) for word in words]
    if not words:
        raise ValueError("pasted_line needs at least the program's word")
    if not (sys.platform == "win32" if windows is None else windows):
        return " ".join(_posix_word(word) for word in words)
    program, rest = words[0], words[1:]
    head = program if _PS_PROGRAM.fullmatch(program) else f"& {_ps_quote(program)}"
    if not any(_legacy_differs(word) for word in rest):
        return " ".join([head, *(word if _PS_PLAIN.fullmatch(word) else _ps_quote(word)
                                 for word in rest)])
    body = " ".join([head, *(word if _PS_PLAIN.fullmatch(word)
                             else _ps_quote(_windows_word(word)) for word in rest)])
    return f"{_PS_LEGACY}{body} }}"


def _posix_word(word: str) -> str:
    """One word for a POSIX shell; a leading `=`, which zsh expands, is quoted too. A word
    `shlex.quote` leaves bare holds no quote, so single quotes alone hold it."""
    quoted = shlex.quote(word)
    return f"'{word}'" if word.startswith("=") and quoted == word else quoted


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
