"""Whether a person is at the terminal of a `moxi install`, for the questions it asks.

An install runs each setup in a child process of its own (`moxi._settle`), and in every
process Moxi started `moxi.terminal.person()` is False. Who typed the command is a fact
about the command, so `moxi install` takes it once, of itself (`moxi.terminal.person()`),
before it starts anything, and hands it to each settle child:

- `hand_over(env, person=...)` writes the answer into a child's environment
  (`INSTALL_PERSON_ENV`), over whatever stood there, so a value the install was itself
  started with never reaches a setup.
- `take(claimed=...)` is the child's, as it takes the install's claim on the core lock
  (`moxi.files.adopt_core_claim`). It takes the answer out of the environment, so nothing
  a setup starts finds it, and keeps a yes only where the claim checked.
- `person()` is what a question asks. In a settle child it is True only for a yes that
  was kept, and where this process finds for itself that terminals are on both its
  standard streams, that no agent harness is above it (`moxi.terminal.agent()`), and that
  the process that started it is a `moxi install`, whatever its environment is made of and
  whatever its script is called, with nothing of Moxi's or an agent's above that
  (`moxi.terminal._walk.under_typed_install`). The answer and the claim are an
  environment and an open file, which any shell line can hand on, so they never make a
  person by themselves. That last look is taken once, when the first question that passes
  the others is about to be put. In every other process, a module's own setup command for
  one, `person()` is `moxi.terminal.person()`.

Only the questions of an install go by this: `moxi.choices.ask_own`, moving a file aside
under `--replace`, and those of `--units-only`. A yes to one of the last is recorded as the
person's, and services counts it as the operator's approval of that timer. Every other
approval, and a change a module keeps for the operator, goes by `moxi.terminal.person()`
and stays refused in a settle child.

Like that test this is a fence for agents that follow their rules, not a security boundary.
What is left is where a `moxi install` typed instead would ask as well: the person's own
terminal, and whatever else `moxi.terminal.person()` takes for one, such as a process that
dropped the start mark with nothing of Moxi's or an agent's above it. There a program made
to pose as `moxi install` can still put these questions: a Python program, a shell copied
under a Python's name that runs a file which also holds an install's text, or a shell that
starts the step and then becomes an install itself.
"""

from __future__ import annotations

import os
import sys
from collections.abc import MutableMapping

#: The variable through which an install tells a settle child whether a person is there:
#: `1` for yes, `0` for no. Only `take` reads it.
INSTALL_PERSON_ENV = "MOXI_INSTALL_PERSON"

#: What this process was told, as a settle child; None in every other process.
_told: bool | None = None
#: Whether a typed install started this process, once it was looked at.
_typed: bool | None = None


def hand_over(env: MutableMapping[str, str], *, person: bool) -> None:
    """Write the install's answer into a child's environment, over any value there."""
    env[INSTALL_PERSON_ENV] = "1" if person else "0"


def take(*, claimed: bool) -> None:
    """Take the install's answer out of this process's environment and keep it; `claimed`
    says whether this process holds the install's claim on the core lock."""
    global _told
    value = os.environ.pop(INSTALL_PERSON_ENV, None)
    _told = claimed and value == "1"


def person() -> bool:
    """Whether a person is there to answer a question of an install (module doc)."""
    global _typed
    from . import terminal
    from .terminal._record import _stream_terminal

    if _told is None:
        return terminal.person()
    if not (_told and _stream_terminal(sys.stdin, is_output=False)
            and _stream_terminal(sys.stdout, is_output=True)
            and terminal.agent() is None):
        return False
    if _typed is None:
        from .terminal import _walk

        _typed = _walk.under_typed_install()
    return _typed
