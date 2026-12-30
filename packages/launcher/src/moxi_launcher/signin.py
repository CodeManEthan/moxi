"""A harness's sign-in, read with its own status command: no model request is spent.

`read(harness, env, remote=...)` reads one harness's sign-in in the environment a launch
gives it (`env`), each command bounded at `BOUND_S` through `moxi.proc.run`, stdin closed.
The first of these that holds gives its state:

1. The command isn't found (`targets.locate`, with the catalog's search folders when
   `remote` is set): `not-installed`.
2. The status command (`[catalog.signin] status`, after the found command) answers that
   it is signed in: `signed-in`.
3. On a system the catalog's `[catalog.signin.keychain]` names, `security
   find-generic-password -s <item>` (attributes only: it prints no secret and answers while
   the keychain is locked) exits 0: `signed-in-keychain`, the sign-in is there and a launch
   from another machine reaches it only in the desktop session. Exit 44 (no such item)
   goes on; any other answer is `unknown` with its line.
4. The environment holds one of the catalog's `env` names: `unknown`, since the status
   command doesn't judge a sign-in through the environment.
5. The status command answers that it is not signed in: `signed-out`.
6. Anything else, or the bound: `unknown`, with its last line.

Where the core's harness table (`moxi.harnesses`) declares the status answer of this very
command (its `signin_status`, whose arguments are the catalog's), the answer is the JSON
object the command prints on stdout, read as usage reads it: its declared `signed_in`
field, a boolean, says signed in or not, whatever the exit code. Where the answer can't
be read so (no JSON object, no boolean in that field, no declaration), the exit code
answers: 0 signed in, 1 not. For stdout that is JSON a reading's `why` names the field it
missed and the exit code, or says what the answer said, never a value of the answer;
other output is quoted by its last line.

A harness whose table names a `model_flag` (Pi's `pi auth check`, which needs a provider
or a model) runs its status command with `<model_flag> <model>`, the launch's model,
after the status arguments; a read with no model is `unknown`, with the fix "user
required: pick a model, or run <login>", and runs no command past the search.

A harness with no `[catalog.signin]` table reads `unknown`. The reading's `fix` says what
the user does; a step only the person can do starts "user required:".
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass

from moxi import harnesses as harness_table, proc

from . import catalog, targets

#: Seconds each command of a reading may take.
BOUND_S = 15.0
#: The states a reading gives.
SIGNED_IN = "signed-in"
SIGNED_IN_KEYCHAIN = "signed-in-keychain"
SIGNED_OUT = "signed-out"
UNKNOWN = "unknown"
NOT_INSTALLED = "not-installed"
STATES = (SIGNED_IN, SIGNED_IN_KEYCHAIN, SIGNED_OUT, UNKNOWN, NOT_INSTALLED)
#: The program that reads a macOS keychain item, and its exit status for no such item.
SECURITY = "/usr/bin/security"
NO_ITEM = 44
#: The words "user required" start a step only the person can do with.
USER_REQUIRED = "user required"


@dataclass(frozen=True)
class Reading:
    """One harness's sign-in: its `state`, `why` it reads so (None for `signed-in`),
    `fix`, what the user does (None when nothing is to do), `found`, where its command
    was found (`targets.Located`), and `status`, the status command as a person types
    it."""

    harness: str
    state: str
    why: str | None = None
    fix: str | None = None
    found: targets.Located | None = None
    status: str | None = None

    def as_dict(self) -> dict:
        """The reading as a run's answer and `signins --json` give it."""
        found = self.found
        return {"harness": self.harness, "state": self.state, "why": self.why,
                "fix": self.fix, "command": found.path if found else None,
                "search_dir": found.search_dir if found else None}


def program(harness: str) -> str:
    """The program a harness's launches run: a plain harness's `command`, else its
    name."""
    return catalog.load(harness).command or harness


def read(harness: str, env: Mapping[str, str], *, remote: bool = False,
         where: str = "this machine", system: str | None = None,
         model: str | None = None) -> Reading:
    """`harness`'s sign-in in `env` (see the module's text). `remote` adds the catalog's
    search folders after `PATH`; `where` names the machine in a fix; `system` is the
    system the keychain table is read for (default this one's); `model` is the launch's
    model, which a table with a `model_flag` passes to its status command."""
    table = catalog.load(harness).signin
    search_dirs = targets.search_dirs(harness, env) if remote else ()
    found = targets.locate(program(harness), env, search_dirs=search_dirs)
    if found.path is None:
        looked = f", nor in {', '.join(search_dirs)}" if search_dirs else ""
        return Reading(harness, NOT_INSTALLED, f"not on PATH{looked}",
                       "install it there, or add its folder to that PATH"
                       if remote else "install it, or put it on PATH", found)
    if table is None:
        return Reading(harness, UNKNOWN, f"the launcher knows no sign-in check for "
                       f"{harness}", None, found)
    run_env = (dict(env) if found.search_dir is None
               else targets.with_search_dir(env, found.search_dir))
    asked = list(table.status)
    if table.model_flag is not None:
        if not model:
            return Reading(harness, UNKNOWN, f"{harness}'s sign-in is read for a model, and "
                           "the launch names none", f"{USER_REQUIRED}: pick a model, or run "
                           f"{table.login}", found)
        asked += [table.model_flag, model]
    status = " ".join((program(harness), *asked))
    code, said, out = _ask([found.path, *asked], run_env)
    signed_in, plain = _answer(_declared_field(harness, asked), out, code)
    if signed_in is None:
        signed_in = {0: True, 1: False}.get(code)
    if signed_in:
        return Reading(harness, SIGNED_IN, None, None, found, status)
    item = table.keychain.get(system or targets.SYSTEM)
    if item is not None:
        key_code, key_said, _out = _ask([SECURITY, "find-generic-password", "-s", item],
                                        run_env)
        if key_code == 0:
            return Reading(harness, SIGNED_IN_KEYCHAIN, "in the login keychain", None,
                           found, status)
        if key_code != NO_ITEM:
            return Reading(harness, UNKNOWN, f"the keychain item {item!r} could not be "
                           f"read: {key_said}", None, found, status)
    named = [name for name in table.env if env.get(name)]
    if named:
        return Reading(harness, UNKNOWN, f"signs in through its environment "
                       f"({named[0]}), which its status command doesn't judge", None,
                       found, status)
    if signed_in is False:
        return Reading(harness, SIGNED_OUT, f"{status} {plain or f'says {said}'}",
                       f"{USER_REQUIRED}: sign in to {harness} on {where}"
                       + (" as the user ssh reaches there" if remote else "")
                       + f": run {table.login}" + (" there" if remote else "")
                       + ", then launch again", found, status)
    return Reading(harness, UNKNOWN, f"{status} {plain or f'answered {said}'}", None, found,
                   status)


def _declared_field(harness: str, asked: list[str]) -> str | None:
    """The field of the status answer that holds whether `harness` is signed in, where the
    core's harness table declares the answer of the command run with `asked`; else
    None."""
    facts = harness_table.built_in().get(harness)
    declared = facts.signin_status if facts is not None else None
    if declared is None or tuple(asked) != tuple(declared.args):
        return None
    return declared.signed_in


def _answer(field: str | None, out: str, code: int | None) -> tuple[bool | None, str | None]:
    """What a declared status answer says: whether it is signed in (None when stdout holds
    no JSON object with a boolean `field`), and, for stdout that is JSON at all, the plain
    words a reading's `why` gives in place of its last line, which may hold a value of
    the answer (an address, an organisation). With no `field`: None, None."""
    if field is None:
        return None, None
    try:
        data = json.loads(out)
    except ValueError:
        return None, None
    value = data.get(field) if isinstance(data, dict) else None
    if isinstance(value, bool):
        return value, "says it is signed in" if value else "says it is not signed in"
    return None, f"exits {code} with no boolean {field} in its answer"


def _ask(argv: list[str], env: Mapping[str, str]) -> tuple[int | None, str, str]:
    """One command's exit status (None at the bound or when it can't start), its last line
    (stdout's, else stderr's) or why it gave none, and its whole stdout ("" when it gave
    none)."""
    try:
        done = proc.run(argv, timeout_s=BOUND_S, env=dict(env))
    except subprocess.TimeoutExpired:
        return None, f"no answer in {BOUND_S:g} s", ""
    except OSError as exc:
        return None, f"it could not start ({exc})", ""
    out = _text(done.stdout)
    for text in (out, _text(done.stderr)):
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if lines:
            return done.returncode, lines[-1], out
    return done.returncode, f"nothing, exit {done.returncode}", out


def _text(data) -> str:
    if isinstance(data, bytes):
        return data.decode("utf-8", errors="replace")
    return data or ""


def line(reading: Reading) -> str:
    """One harness's line as `signins` prints it, after two spaces."""
    found = reading.found
    where = f" ({found.path})" if found is not None and found.path else ""
    head = {SIGNED_IN: "signed in", SIGNED_IN_KEYCHAIN: "signed in, in the login keychain",
            SIGNED_OUT: "signed out", UNKNOWN: "can't tell", NOT_INSTALLED: "not installed"
            }[reading.state]
    if reading.state == SIGNED_IN:
        return f"{reading.harness}: {head}{where}"
    if reading.state == SIGNED_IN_KEYCHAIN:
        return (f"{reading.harness}: {head}{where}; a launch from another machine runs in "
                "the desktop session")
    if reading.state in (NOT_INSTALLED, SIGNED_OUT):
        return f"{reading.harness}: {head} ({reading.why})"
    return f"{reading.harness}: {head}{where} ({reading.why})"


def harnesses() -> tuple[str, ...]:
    """The harnesses `signins` reads by default: every shipped catalog's."""
    return catalog.HARNESSES


__all__ = ["BOUND_S", "NOT_INSTALLED", "SIGNED_IN", "SIGNED_IN_KEYCHAIN", "SIGNED_OUT",
           "STATES", "UNKNOWN", "USER_REQUIRED", "Reading", "harnesses", "line",
           "program", "read"]
