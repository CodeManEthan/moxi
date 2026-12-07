"""What a slots call raises when it does not do what was asked.

- `Refused(reason, words, holder=None)`: slots declined to act on what it found. `reason`
  is one machine word from `REASONS`; `words` says it for a person, with the command that
  fixes it; `holder` names who has the slot, for a taken one (set by the calls that claim
  slots).
- `TryAgain`: the module lock was not had in its wait, or the server is not answering
  yet. Trying again later may work; a command exits 75 on it.
- `TmuxError`: a tmux call failed, or tmux itself cannot be run. A command exits 1 on it.
- `RegistryError`: the registry file cannot be read or written. A command exits 1 on it.
- `UsageError` (also a `ValueError`): the call's arguments are wrong (a number outside
  1-999, a name that breaks the name rule). A command exits 2 on it.
- `PaneCapError`: a launch's pane would run under a memory cap that can't be made here, or
  under none where one is required; nothing was started, and the message says why and
  which setting fixes it.

Reads return typed results and never raise for "empty".
"""

from __future__ import annotations

#: Every reason a `Refused` may carry.
REASONS = ("occupied", "held", "missing", "in-use", "no-slot", "no-free-slot", "live-pane",
           "name-taken", "job-running", "unsupported", "changed", "batch-argv")


class SlotsError(Exception):
    """The base of everything slots raises on purpose."""


class Refused(SlotsError):
    """slots declined to act: `reason` is the word, `words` the sentence with its fix."""

    def __init__(self, reason: str, words: str, holder: object = None):
        if reason not in REASONS:
            raise ValueError(f"a refusal's reason is one of {', '.join(REASONS)}, "
                             f"not {reason!r}")
        super().__init__(words)
        self.reason = reason
        self.words = words
        self.holder = holder


class TryAgain(SlotsError):
    """The lock was not had in its wait, or the server is not answering yet."""


class TmuxError(SlotsError):
    """A tmux call failed, or tmux cannot be run; the message says which and why."""


class RegistryError(SlotsError):
    """The registry cannot be read (or written); the message names the file and why."""


class UsageError(SlotsError, ValueError):
    """An argument is wrong; the message says which and what is allowed."""


class PaneCapError(SlotsError):
    """A pane's memory cap is on and can't be made here, or is required and absent."""


__all__ = ["REASONS", "SlotsError", "Refused", "TryAgain", "TmuxError", "RegistryError",
           "PaneCapError", "UsageError"]
