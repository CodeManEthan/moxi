"""The connector's page: the routes its page server answers, declared as data.

`page` is the sign-in's own page, which the door serves to a chat app; this module is the
page the browser UI shell serves at the desk.

Every route is a read, none is the gateway's and none is confirmed. Every answer carries
`state` (`up` or `error`), `detail` (null when up) and `today`, the page server's date in
the shown zone (`moxi.times`), `YYYY-MM-DD`. No answer holds a hash, secret, token, code or
client id, and no route sets the switch on, adds a tunnel entry or makes a code or a key.

The module is not announced: the connector's announcement names no `PAGE` and no
`COMPONENTS`, so the shell shows nothing of it. Only a page server and loopback's export
command import it, each in a process of its own. The connector's distribution doesn't
require ui, which comes with the `ui` extra, so this module reaches loopback, ui's
page-server base, only through `moxi.modules.load("ui", interface=5)` and raises
`ImportError` when that fails: interface 5 has the job runner, so an older ui reads as too
old, never as a missing name.
"""

from __future__ import annotations

from moxi import modules

_ui = modules.load("ui", interface=5)
if not _ui.ok:
    raise ImportError(f"the connector's page needs the ui module: {_ui.reason}")
lb = _ui.api.loopback

#: The two states an answer is in.
UP = "up"
ERROR = "error"

#: What every answer carries.
COMMON = {
    "state": lb.Out("string"),
    "detail": lb.Out("string", nullable=True),
    "today": lb.Out("string"),
}

PAGE = lb.Page(routes=())

__all__ = ["COMMON", "ERROR", "PAGE", "UP"]
