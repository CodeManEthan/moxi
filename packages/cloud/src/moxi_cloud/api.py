"""cloud's API, interface 1: what a start returns, as data.

A module that takes cloud reaches this through the core, so cloud stays optional for it:

    found = moxi.modules.load("cloud", interface=1)

`Started` is a start's result and `Line` one line of it.
"""

from __future__ import annotations

from dataclasses import dataclass

#: A `Line`'s states.
DONE = "done"
SKIPPED = "skipped"
WARNING = "warning"
NOT_CHECKED = "not-checked"
STATES = (DONE, SKIPPED, WARNING, NOT_CHECKED)
#: The ways a session starts.
LINK = "link"
CLI = "cli"
HOWS = (LINK, CLI)


@dataclass(frozen=True)
class Line:
    """One line of a start: the piece it is about, its state (one of `STATES`) and its
    text, the whole line a person reads."""

    piece: str
    state: str
    text: str


@dataclass(frozen=True)
class Started:
    """What a start did.

    `ok` is true when the link was made or `claude --cloud` exited 0; `how` is `link` or
    `cli`; `project` the project repo's `owner/name`, or None when refused before it was
    known; `data_repos` the `owner/name` of each data repo the session gets or must
    attach, in link order; `lines` every line of the start's steps and `--cli`'s cost
    lines; `link` the session link (`how="link"`); `session` the first session URL
    `claude` printed (`how="cli"`); `output` `claude`'s output as plain lines
    (`how="cli"`); `refused` the refusal line, or None; `code` the exit code the CLI uses.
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


__all__ = ["CLI", "DONE", "HOWS", "LINK", "Line", "NOT_CHECKED", "SKIPPED", "STATES",
           "Started", "WARNING"]
