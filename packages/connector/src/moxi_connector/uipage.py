"""The connector's page: the routes its page server answers, declared as data.

`page` is the sign-in's own page, which the door serves to a chat app; this module is the
page the browser UI shell serves at the desk.

    GET /api/signins  every sign-in and key the grants file keeps, `live` and `ended`, each
                      with its label, app, the name its client gave, kind, identity, when
                      made, last used and ended, by what, whether it is stale, and its
                      facilitate switch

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

#: A name a person or an app typed or gave, which the gateway cuts.
_NAME = lb.Out("string", mark="redact", nullable=True)
_MAYBE = lb.Out("string", nullable=True)
_MAYBE_TIME = lb.Out("float", nullable=True)

#: One sign-in or key. `id` is the grant's id, a key the page keeps and never draws;
#: `kind` is `sign-in` or `key`; `state` is `live`, `revoked` or `expired`; `revoked` is
#: when it was revoked and `revoked_by` by what (`cli`, `disable`, `stop`,
#: `refresh-reuse`, `page`); `stale` is null when the address set now can't be read.
SIGNIN = lb.Out("table", items={
    "id": lb.Out("string"),
    "label": _NAME,
    "app": _NAME,
    "client_name": _NAME,
    "kind": lb.Out("string"),
    "identity": _MAYBE,
    "made": _MAYBE_TIME,
    "used": _MAYBE_TIME,
    "stale": lb.Out("bool", nullable=True),
    "facilitate": lb.Out("bool"),
    "state": lb.Out("string"),
    "revoked": _MAYBE_TIME,
    "revoked_by": _MAYBE,
})
#: The keys of a sign-in's row, in the order `SIGNIN` declares them.
SIGNIN_KEYS = tuple(SIGNIN.items)

SIGNINS = {
    **COMMON,
    "live": lb.Out("list", items=SIGNIN),
    "ended": lb.Out("list", items=SIGNIN),
}

PAGE = lb.Page(
    routes=(
        lb.Route("/api/signins", "read", "moxi_connector.uipagehandlers:signins",
                 returns=SIGNINS),
    ),
)

__all__ = ["COMMON", "ERROR", "PAGE", "SIGNIN", "SIGNINS", "SIGNIN_KEYS", "UP"]
