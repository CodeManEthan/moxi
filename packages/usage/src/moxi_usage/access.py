"""Who may run `moxi usage`: the level a launch stamps on the agents it starts.

The launcher stamps its `usage_cli` row under `CLI_ENV` on every launch. A process that
holds the stamp runs usage's commands at that level:

* `CLI_OFF`: every command is refused, `--help` and a bare `moxi usage` included.
* `CLI_OWN`: a command is admitted only when it names a session and that session is one
  of the caller's own, as the launcher's `own_sessions` answers it for the caller's
  environment: `context`, `restart-point`, `marks` or `requests` with a SESSION, and
  `terms --session`. Every other command is refused without the launch log being read.
  Arguments are parsed first, so an argument error and `--help` exit as argparse makes
  them.
* `CLI_ALL`: every command runs.

A value other than the three, an empty one included, reads as `CLI_OFF`. A process
without the stamp (the user's own terminal, an agent opened by hand outside the launcher)
is never limited. A refusal is one line on stderr and exit 3 (`moxi.exit.REFUSED`).

`is_refused` answers the same question for a text that names a usage command, adding
turns' `refused_command` where turns is installed; `wording` picks the text's words by it.
This is a guard on honest agents, not a security boundary.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping, Sequence
from typing import Any

#: The name the launcher stamps a launch's `usage_cli` level under.
CLI_ENV = "MOXI_USAGE_CLI"
#: The level that refuses every usage command.
CLI_OFF = "off"
#: The level that admits only commands that name the caller's own session.
CLI_OWN = "own"
#: The level that admits every usage command.
CLI_ALL = "all"
#: The three levels, in the order the launcher's row lists them.
LEVELS = (CLI_OFF, CLI_OWN, CLI_ALL)
#: The launcher's interface that has `own_sessions`.
OWN_LAUNCHER_INTERFACE = 9
#: The words every usage command starts with, as a text names it.
_PREFIX = ("moxi", "usage")

#: Each command by its words, with the parsed argument that holds the session it names
#: at `CLI_OWN`; None for a command `CLI_OWN` never admits. Every verb the parser has is
#: here, so a verb added later is sorted before it runs at `CLI_OWN`.
COMMANDS: Mapping[tuple[str, ...], str | None] = {
    # keep-sorted start
    ("accounts",): None,
    ("context",): "session",
    ("daily",): None,
    ("index",): None,
    ("limits",): None,
    ("marks",): "session",
    ("models",): None,
    ("monthly",): None,
    ("points", "group"): None,
    ("points", "jobs"): None,
    ("points", "record"): None,
    ("points",): None,
    ("prices", "update"): None,
    ("prices",): None,
    ("projects",): None,
    ("requests",): "session",
    ("restart-point",): "session",
    ("room",): None,
    ("sessions",): None,
    ("skills",): None,
    ("terms",): "session",
    # keep-sorted end
}
#: The option that names a command's session where it is not the first word after the
#: command.
_SESSION_OPTION = {("terms",): "--session"}

OFF_LINE = ("{prog}: refused: this agent's launch sets usage_cli = off. Usage numbers are "
            "for the user to read at their own terminal; the launcher's queue reads the "
            "limits itself and starts or holds work on its own, so no agent needs them.")
OWN_LINE = ("{prog} {command}: refused: usage_cli = own admits only commands that name "
            "this agent's own session (context, restart-point, marks or requests with its "
            "id, terms --session with it). Account-wide numbers are for the user to read "
            "at their own terminal; the launcher's queue reads the limits itself.")
NONE_OWN_LINE = ("{prog} {command}: refused: usage_cli = own, and {why}, so no session is "
                 "its own here.")
#: Why no session is the caller's own, by what reading the launch log found.
NO_ID = "the launch log knows no session id of this agent's launch"
BUSY = "the launch log was busy; try again"
TOO_NEW = "the launch log was written by a newer launcher"
UNREADABLE = "the launch log can't be read: {error}"


def level(env: Mapping[str, str] | None = None) -> str | None:
    """The level `env` (this process's environment when None) runs usage's commands at:
    the stamp's value when it is one of `LEVELS`, `CLI_OFF` for any other value, and None
    when there is no stamp, which is no limit."""
    value = (os.environ if env is None else env).get(CLI_ENV)
    if value is None:
        return None
    return value if value in LEVELS else CLI_OFF


def command(parsed: Any) -> tuple[tuple[str, ...], str | None]:
    """The command parsed arguments hold, as its words (`("points", "jobs")`), and the
    session it names, None when it names none. A verb's own verb is held under
    `<verb>_verb`, as `points jobs` holds `jobs`."""
    verb = str(parsed.verb)
    words = (verb,)
    child = getattr(parsed, f"{verb.replace('-', '_')}_verb", None)
    if child:
        words += (str(child),)
    where = COMMANDS.get(words)
    session = getattr(parsed, where, None) if where else None
    return words, (str(session) if session else None)


def refusal(prog: str, words: Sequence[str], session: str | None, *,
            env: Mapping[str, str] | None = None) -> str | None:
    """The line refusing the command `words` naming `session` to a process whose
    environment is `env` (this process's when None), or None when it is admitted. At
    `CLI_OWN` it reads the launch log only for a command that names a session."""
    found = level(env)
    if found is None or found == CLI_ALL:
        return None
    if found != CLI_OWN:
        return OFF_LINE.format(prog=prog)
    words = tuple(words)
    said = " ".join(words)
    if not session or COMMANDS.get(words) is None:
        return OWN_LINE.format(prog=prog, command=said)
    own, why = own_sessions(env)
    if why is not None:
        return NONE_OWN_LINE.format(prog=prog, command=said, why=why)
    if not own:
        return NONE_OWN_LINE.format(prog=prog, command=said, why=NO_ID)
    if session not in own:
        return OWN_LINE.format(prog=prog, command=said)
    return None


def own_sessions(env: Mapping[str, str] | None = None) -> tuple[frozenset[str], str | None]:
    """The caller's own session ids, as the launcher's `own_sessions` (interface 9)
    answers for `env` (this process's environment when None), and None; or an empty set
    and why the launch log could not say. An empty set and None when the launcher is not
    installed here or lacks interface 9."""
    from moxi import modules
    from moxi import store as core_store

    found = modules.load("launcher", interface=OWN_LAUNCHER_INTERFACE)
    if not found.ok or found.api is None:
        return frozenset(), None
    busy = getattr(found.api, "Busy", None)
    try:
        return frozenset(found.api.own_sessions(None if env is None else dict(env))), None
    except Exception as exc:  # noqa: BLE001 -- every failure refuses, none admits
        if isinstance(busy, type) and isinstance(exc, busy):
            return frozenset(), BUSY
        if isinstance(exc, core_store.StoreTooNew):
            return frozenset(), TOO_NEW
        error = " ".join(str(exc).split()) or type(exc).__name__
        return frozenset(), UNREADABLE.format(error=error)


def print_refusal(line: str) -> int:
    """Print the refusal `line` on stderr and give `moxi.exit.REFUSED`."""
    from moxi import exit as codes

    print(line, file=sys.stderr)
    return codes.REFUSED


# --- texts that name a usage command ---------------------------------------------------

def is_refused(words: str | Sequence[str], env: Mapping[str, str] | None = None) -> bool:
    """Whether a process whose environment is `env` (this process's when None) would be
    refused the usage command `words` (`moxi usage index`, a string split at blanks, or
    its words): by its level, as `refusal` decides it with the session the words name,
    or by turns' `refused_command` where turns is installed. A turns without it, or one
    whose helper can't load or fails, refuses nothing."""
    env = os.environ if env is None else env
    said = list(words.split() if isinstance(words, str) else words)
    rest = tuple(said[len(_PREFIX):] if tuple(said[:len(_PREFIX)]) == _PREFIX else said)
    key = next((rest[:size] for size in (2, 1) if rest[:size] in COMMANDS), rest[:1])
    if refusal("moxi usage", key, _named_session(key, rest[len(key):]), env=env):
        return True
    return _turns_refuses(env, said)


def wording(words: str | Sequence[str], *, run: str, person: str,
            env: Mapping[str, str] | None = None) -> str:
    """`run`, the text telling its reader to run the usage command `words`, when the
    reader's process may run it (`is_refused`); else `person`, the text naming the user
    at their own terminal."""
    return person if is_refused(words, env) else run


def _named_session(key: tuple[str, ...], rest: Sequence[str]) -> str | None:
    """The session the words after the command `key` name: the word after its session
    option where it has one, else its first word that is no option."""
    option = _SESSION_OPTION.get(key)
    if option is not None:
        for at, word in enumerate(rest):
            if word == option and at + 1 < len(rest):
                return rest[at + 1]
            if word.startswith(option + "="):
                return word[len(option) + 1:]
        return None
    return next((word for word in rest if not word.startswith("-")), None)


def _turns_refuses(env: Mapping[str, str], words: Sequence[str]) -> bool:
    from moxi import modules

    found = modules.load("turns")
    if not found.ok:
        return False
    try:
        # turns loads the part that holds the helper when the name is first read, so the
        # read can fail as the call can.
        helper = getattr(found.api, "refused_command", None)
        return callable(helper) and bool(helper(dict(env), list(words)))
    except Exception:  # noqa: BLE001 -- a helper that can't load or fails refuses nothing
        return False


__all__ = ["CLI_ALL", "CLI_ENV", "CLI_OFF", "CLI_OWN", "COMMANDS", "LEVELS", "command",
           "is_refused", "level", "own_sessions", "print_refusal", "refusal", "wording"]
