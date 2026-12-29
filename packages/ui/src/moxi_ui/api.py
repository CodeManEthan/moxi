"""ui's interfaces 2 through 5, the module other Moxi modules reach (`moxi_ui.api`).

Interface 2 is interface 1 (the component contract) plus this module: the check a page
part makes before it writes. Interface 3 is 2 plus `loopback`, ui's page-server base.
Interface 4 adds the person mark a page server reads on its current request.
Interface 5 adds `loopback.jobs`, the thread a page's slow acts run on. A
module whose page is optional reaches it at the point of use, through the `ui` extra it
already declares:

    found = moxi.modules.load("ui", interface=2)
    found.api.check(places, *, programs=None, for_page=True) -> str | None

* `check(places, *, programs=None, for_page=True)`: None when the folders `places(env)`
  resolves from this process's environment agree with those it resolves from the core's
  record of the user's last run in a terminal, else the one line to refuse with
  (`moxi_ui.terminal`).
* `where(platform=None)`: a `Where` (`place`, `step`), where to set a variable for the
  browser shell and the step that makes its next process take it, for a module's own lines.
* `Where`: what `where` gives back.
* `loopback` (interface 3): the module `moxi_ui.loopback.api`, the base every page
  server is built on, which a page module reaches as
  `moxi.modules.load("ui", interface=3).api.loopback`. The name imports the base on its
  first use, so a caller that never reads it pays nothing for it.
* `loopback.jobs` (interface 5): the module `moxi_ui.loopback.jobs`. Its `Jobs` runs a
  page's slow acts one at a time, apart from their requests, and keeps each one's record
  for the page's status route. A page that uses it loads ui at interface 5, so an older
  ui reads as too old, never as a missing name.
* `person()` (interface 4): whether the shell marked the current request as coming from
  a browser or phone session opened from the operator's own terminal.
* `PERSON_HEADER` (interface 4): the header the shell uses for that mark.
* `PERSON_ENV` (interface 4): the variable Settings puts on its own marked `moxi config`
  write child.

A page act that writes calls `check` before it writes anything and refuses with the line;
a page read may show the line as a note. A page part that can't load ui at interface 2
refuses its write and shows why with the step that fixes it: install moxi-ui when the load
finds none, update moxi-ui when it finds an older one. It never writes unchecked.

Loading this module imports only the standard library, so every `moxi.modules.load("ui")`
caller, the shell's own loaders among them, pays nothing for it.
"""

from __future__ import annotations

from .terminal import Where, check, where

__all__ = [
    "PERSON_ENV",
    "PERSON_HEADER",
    "Where",
    "check",
    "loopback",
    "person",
    "where",
]

#: The variable Settings puts on its own marked `moxi config` write child.
PERSON_ENV = "MOXI_UI_PERSON"


def person() -> bool:
    """Whether the current page request carries the shell's person mark."""
    from .loopback.person import request_mark
    if request_mark.get():
        return True
    # The shell serves its own page without proxying it, so its authenticated session
    # supplies the same mark directly. Import only on the call: loading the API stays a
    # standard-library-only operation for module discovery.
    from .session import person_mark
    return person_mark.get()


def __getattr__(name):
    """The loopback names, imported on their first read and kept as plain globals."""
    if name == "PERSON_HEADER":
        from .loopback.person import PERSON_HEADER
        globals()[name] = PERSON_HEADER
        return PERSON_HEADER
    if name == "loopback":
        from .loopback import api as loopback
        globals()["loopback"] = loopback
        return loopback
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
