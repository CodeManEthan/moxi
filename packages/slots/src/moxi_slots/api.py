"""slots' API: the module other code calls (the launcher above all).

A slot is a numbered tmux session on the module's own tmux server, which you attach to
once; sessions come and go in it and your attachment survives them. Every call reaches
the server through the socket under this process's `MOXI_HOME`, so a caller gets its own
server by setting `MOXI_HOME`; there is no socket argument.

What a call raises when it does not do what was asked:

- `Refused(reason, words, holder)`: declined, `reason` a word of `REASONS`;
- `TryAgain`: the module lock not had in 10 s, or the server not yet answering;
- `TmuxError`: a tmux call failed;
- `RegistryError`: the registry can't be read or written;
- `UsageError` (a `ValueError`): an argument is wrong;
- `PaneCapError`: `start`, `respawn` or `run_job` found the pane's memory cap on and
  impossible here, or required and absent; nothing started.

All of them are `SlotsError`s.

Reads (`list_slots`, `show`, `job`, `jobs`) take no lock and return typed results;
`list_slots` never raises, and says when it could not read (`Listing.ok` False). Every
change runs under the module lock.

`start` and `respawn` place a launch in a slot and `run_job` runs a detached one: the
launch's environment goes through a private file the pane's trampoline reads, never
through tmux, and each returns once the command has started or has not (`exec`
`started`, `failed` or `unconfirmed`). `wait_ended` waits for a run pane to end. Each
placement is a run: the slot's `last` records its token (`run`), the tmux server it was
placed under (`server`), the caller's `status_trusted`, and, once its pane dies, how it
ended (`ended`, a `RunEnd`).

`read_screen` says which of the given screens (`AGY_CARD`, `AGY_FILE_ACCESS`, `AGY_QUOTA`, `AGY_TRUST_DIR`,
`CLAUDE_TRUST_DIR`, `CLAUDE_ADD_DIR`, `CLAUDE_DEV_CHANNELS`, `CLAUDE_BYPASS_WARNING`,
`CLAUDE_EXIT_DIALOG`, `CLAUDE_THEME_PICKER`, `CLAUDE_WELCOME`,
`CLAUDE_CHROME_DIALOG`) a slot's run pane shows;
`answer_screen` answers one by its keys after a full match, and is the only call that
sends a key. `AGY_CARD`, `AGY_FILE_ACCESS`, `AGY_QUOTA`, `AGY_TRUST_DIR` and the last three Claude screens are
read only: `answer_screen` refuses them. `CLAUDE_ADD_DIR` names a directory, and is
answered only bound to one with `Screen.for_dir`, while it names exactly that one.
`capture` gives the run pane's visible rows as plain text, through the same read;
a slot with no run pane is answered in its `why`, not raised.
`pane_use` is the read behind a check for a person at the pane.

Each slot reads `crashed` when its last run was going when its tmux server went down;
slots never acts on it. `settle` ends a slot's crashed reading without a run.

`supported()` says whether slots runs here; a launcher that finds it false treats slots
as absent.
"""

from __future__ import annotations

from .errors import (REASONS, PaneCapError, Refused, RegistryError, SlotsError, TmuxError,
                     TryAgain, UsageError)
from .answer import answer_screen, capture, pane_use, read_screen
from .jobs import job, jobs, run_job
from .launch import respawn, start, wait_ended
from .model import (Answer, Capture, Drift, Ended, Hold, Job, Last, Listing, PaneUse,
                    Placed, Removed, RunEnd, Seen, Slot)
from .screens import (AGY_CARD, AGY_FILE_ACCESS, AGY_QUOTA, AGY_TRUST_DIR, CLAUDE_ADD_DIR,
                      CLAUDE_BYPASS_WARNING, CLAUDE_CHROME_DIALOG,
                      CLAUDE_DEV_CHANNELS,
                      CLAUDE_EXIT_DIALOG, CLAUDE_THEME_PICKER, CLAUDE_TRUST_DIR,
                      CLAUDE_WELCOME, Screen)
from .slots import (attach_argv, create, hold, list_slots, release, remove, rename, settle,
                    show)
from .support import Support, supported

__all__ = ["AGY_CARD", "AGY_FILE_ACCESS", "AGY_QUOTA", "AGY_TRUST_DIR", "REASONS", "Refused", "TmuxError", "TryAgain", "RegistryError", "SlotsError",
           "PaneCapError", "UsageError", "Support", "supported", "Slot", "Hold", "RunEnd", "Last", "Listing",
           "Drift", "Removed", "Placed", "Job", "Ended", "list_slots", "show", "create",
           "remove", "rename", "hold", "release", "settle", "attach_argv", "start",
           "respawn", "wait_ended",
           "run_job", "job", "jobs", "Screen", "Seen", "Answer", "PaneUse", "Capture",
           "CLAUDE_ADD_DIR", "CLAUDE_TRUST_DIR", "CLAUDE_DEV_CHANNELS", "CLAUDE_BYPASS_WARNING",
           "CLAUDE_EXIT_DIALOG", "CLAUDE_THEME_PICKER", "CLAUDE_WELCOME",
           "CLAUDE_CHROME_DIALOG", "read_screen",
           "answer_screen", "capture", "pane_use"]
