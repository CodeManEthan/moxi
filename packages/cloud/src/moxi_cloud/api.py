"""cloud's API, interface 1: what a start returns, as data.

A module that takes cloud reaches this through the core, so cloud stays optional for it:

    found = moxi.modules.load("cloud", interface=1)

`start(*, key=None, root=None, task=None, how="link") -> Started` gets a project's data
ready on your machine and starts its session, the start `moxi cloud start` makes
(`moxi_cloud.start` has every step). `key` is a projects key, or `root` a folder inside
the project's git work tree: exactly one is given. `task` is the session's first
message. `how` is `"link"`, which makes the session's link, or `"cli"`, which needs a
task and runs `claude --cloud <task>` in the project's root on a private terminal of its
own, types nothing into it, and ends it at Claude Code's folder trust question or at
cloud's `cli_wait_s`, each refused. Any other `how` is refused. Called from inside an
agent's session with cloud's `triggers_guard.round` on, its task is judged as the trigger
gate judges a cloud start, and a refusal gives the judge's reasons. It never raises for a
case it refuses: `Started.refused` says why and `code` is 1.

`fire(name, text) -> Started` starts one run of a scheduled task you made on claude.ai,
named in cloud's `tasks` setting, through its API trigger, with `text` as the run's fire
payload (`moxi_cloud.fire` has every step). Its `Started` has `how="fire"` and the run's
link in `session`. It never raises for a case it refuses.

`Started` is a start's result and `Line` one line of it.

Interface 2 adds `start(..., notes=(), own_notes=True)`, `Started.notes` and
`notes_choices(key=None, root=None) -> NotesChoices` for a launch picker.

Interface 3 adds `Started.ready`, `Started.sent`, `Started.status` and
`Started.retry_after_s`: what kind of answer a fire got.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

#: A `Line`'s states.
DONE = "done"
SKIPPED = "skipped"
WARNING = "warning"
NOT_CHECKED = "not-checked"
STATES = (DONE, SKIPPED, WARNING, NOT_CHECKED)
#: The ways `start` starts a session.
LINK = "link"
CLI = "cli"
HOWS = (LINK, CLI)
#: A run of a scheduled task, started through its API trigger (`fire`).
FIRE = "fire"


@dataclass(frozen=True)
class Line:
    """One line of a start: the piece it is about, its state (one of `STATES`) and its
    text, the whole line a person reads."""

    piece: str
    state: str
    text: str


@dataclass(frozen=True)
class NotesGiven:
    """One export a start gave: `given` is attached, in-task, left-out or none;
    `export` notes' state for it, or None when left out; `repo` the GitHub
    owner/name or the own-server host."""

    name: str
    own: bool
    given: str
    export: str | None = None
    repo: str | None = None
    line: str = ""


@dataclass(frozen=True)
class NotesChoice:
    name: str
    label: str
    own: bool
    pickable: bool
    reason: str = ""


@dataclass(frozen=True)
class NotesChoices:
    available: bool
    reason: str = ""
    place_refused: str | None = None
    choices: tuple = ()


@dataclass(frozen=True)
class Started:
    """What a start did.

    `ok` is true when the link was made, `claude --cloud` exited 0 or a fire gave a
    session link; `how` is `link`, `cli` or `fire`; `project` the project repo's
    `owner/name`, or None when refused before it was known; `data_repos` the `owner/name`
    of each data repo the session gets or must attach, in link order; `lines` every line
    of the start's steps and `--cli`'s cost lines; `link` the session link (`how="link"`);
    `session` the first session URL `claude` printed (`how="cli"`), or the run's link
    (`how="fire"`); `output` `claude`'s output as plain lines (`how="cli"`); `refused` the
    refusal line, or None; `code` the exit code the CLI uses.

    The last four are a fire's, and None unless `how` is `fire`: `ready` is false when
    a person must fix cloud's settings, the task's row, its URL, its token or the proxy
    setting before anything can be sent, and true once a request was tried; `sent` is false
    when no connection was made or nothing was sent, and true once the request may have
    reached the service; `status` is the answer's HTTP status, None when no answer came;
    `retry_after_s` its `Retry-After` header in whole seconds, None when absent or
    unreadable.
    """

    ok: bool
    how: str
    project: str | None = None
    data_repos: tuple[str, ...] = ()
    lines: tuple[Line, ...] = ()
    link: str | None = None
    session: str | None = None
    output: tuple[str, ...] = ()
    refused: str | None = None
    code: int = 0
    notes: tuple = ()
    ready: bool | None = None
    sent: bool | None = None
    status: int | None = None
    retry_after_s: int | None = None


def start(*, key: str | None = None, root: str | os.PathLike | None = None,
          task: str | None = None, how: str = LINK, notes=(), own_notes: bool = True) -> Started:
    """Start a session for a project; see the module's docs."""
    from .start import start as _start

    return _start(key=key, root=root, task=task, how=how, notes=tuple(notes),
                  own_notes=own_notes)


def fire(name: str, text: str) -> Started:
    """Start one run of the scheduled task `name` with `text`; see the module's docs."""
    from .fire import fire as _fire

    return _fire(name, text)


def notes_choices(*, key: str | None = None, root: str | os.PathLike | None = None) -> NotesChoices:
    """Every export a picker may offer for this place; never raises."""
    from .start import notes_choices as _choices

    return _choices(key=key, root=root)


__all__ = ["CLI", "DONE", "FIRE", "HOWS", "LINK", "Line", "NOT_CHECKED", "NotesChoice",
           "NotesChoices", "NotesGiven", "SKIPPED", "STATES", "Started", "WARNING",
           "fire", "notes_choices", "start"]
