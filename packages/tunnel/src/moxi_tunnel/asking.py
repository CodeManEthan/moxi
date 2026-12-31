"""Who may say yes to an act, and the command the person runs.

The person at their own terminal, the core's `moxi.terminal.person()`, is asked as before:
the act's lines, then `Go ahead? [y/N]`, and `--yes` answers for them. For any other run
`--yes` is read as nothing: the act changes nothing, and the refusal (exit 3) names the
command for the person to run at their own terminal.

The check stops a slip and guides agents that follow their rules; it is no wall. Any
program that runs as this user can call the provider itself, and a run over `ssh -t`
reads as the person.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence

from moxi import terminal

from .errors import Refused

Confirm = Callable[[list[str]], bool]

#: The words that run tunnel's command line.
PROGRAM = ("moxi", "tunnel")


def command(verb: str, target: str | None = None, *, provider: str | None = None,
            port: int | None = None, hostname: str | None = None, replace: bool = False,
            forget: bool = False, program: Sequence[str] = PROGRAM) -> tuple[str, ...]:
    """The words of the act's command, with every option that changes what it does."""
    words = [*program, verb]
    if target is not None:
        words.append(target)
    if provider is not None:
        words += ["--provider", provider]
    if port is not None:
        words += ["--port", str(port)]
    if hostname is not None:
        words += ["--hostname", hostname]
    if replace:
        words.append("--replace")
    if forget:
        words.append("--forget")
    return tuple(words)


def is_person() -> bool:
    """Whether this run is the person's own, at their own terminal."""
    return terminal.person()


def theirs(words: Sequence[str], why: str | None = None) -> Refused:
    """The refusal of an act that is the person's to say yes to: nothing changed, and the
    command they run at their own terminal."""
    reason = "only the person can say yes to this, at their own terminal; nothing was changed"
    if why:
        reason += f" ({why})"
    return Refused(reason, "run at your own terminal: " + terminal.pasted_line(words))


def person_ask(*, yes: bool, out) -> Confirm:
    """The person's confirm: the lines, then `Go ahead? [y/N]`, which `yes` answers."""

    def ask(lines: list[str]) -> bool:
        for line in lines:
            print(line, file=out)
        if yes:
            return True
        if not (sys.stdin and sys.stdin.isatty()):
            raise Refused("there is no terminal to confirm on",
                          "run it again in a terminal and answer y")
        print("Go ahead? [y/N] ", end="", file=out, flush=True)
        return sys.stdin.readline().strip().lower() in ("y", "yes")

    return ask


def other_ask(words: Sequence[str], *, out) -> Confirm:
    """The confirm of a run that isn't the person's: the lines, then the refusal."""

    def ask(lines: list[str]) -> bool:
        for line in lines:
            print(line, file=out)
        raise theirs(words)

    return ask


def asker(words: Sequence[str], *, yes: bool, out) -> Confirm:
    """The confirm of the act `words`: the person's when this run is theirs, else one
    that changes nothing. The person test runs when the act first asks."""
    chosen: list[Confirm] = []

    def ask(lines: list[str]) -> bool:
        if not chosen:
            chosen.append(person_ask(yes=yes, out=out) if is_person()
                          else other_ask(words, out=out))
        return chosen[0](lines)

    return ask


__all__ = ["Confirm", "PROGRAM", "asker", "command", "is_person", "other_ask", "person_ask",
           "theirs"]
