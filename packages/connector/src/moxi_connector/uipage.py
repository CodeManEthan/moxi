"""The connector's page: the routes its page server answers, declared as data.

`page` is the sign-in's own page, which the door serves to a chat app; this module is the
page the browser UI shell serves at the desk.

    GET /api/door     whether the door is open and working: the switch, what the control
                      socket answered, the address set and the one served, tunnel's
                      record, the last use, the tools, and the faults that need no call
                      log; or only `elsewhere`, ui's line, when this server places the
                      connector's folders where the terminal doesn't
    GET /api/signins  every sign-in and key the grants file keeps, `live` and `ended`, each
                      with its label, app, the name its client gave, kind, identity, when
                      made, last used and ended, by what, whether it is stale, and its
                      facilitate switch
    POST /api/revoke  {grant, job}: revoke one sign-in or key
    POST /api/check   {job}: the check `moxi connector check` runs
    POST /api/shut-off {job}: revoke every sign-in and key, turn the switch off and take
                      down tunnel's public address, each step reported
    GET /api/status   ?job=: how a press's job stands (`uipageacts`)

An act answers 202 with its status link, or 422 with ui's place line. None is the
gateway's and none is confirmed: the step the page draws is the confirmation. Every answer carries
`state` (`up` or `error`), `detail` (null when up) and `today`, the page server's date in
the shown zone (`moxi.times`), `YYYY-MM-DD`. No answer holds a hash, secret, token, code or
client id, and no route sets the switch on, adds a tunnel entry or makes a code or a key.

The page's own files, built from `web/` beside the package, are served from `web/` in it.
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

#: A fault of the Door: its `kind`, what (`one`), why (`two`) and the command that fixes
#: it, null where the words say what to do by hand.
FAULT = lb.Out("table", items={
    "kind": lb.Out("string"),
    "one": lb.Out("string", mark="redact"),
    "two": lb.Out("string", mark="redact"),
    "fix": lb.Out("string", mark="redact", nullable=True),
})

#: The grant used last: which, and when.
LAST_USE = lb.Out("table", nullable=True, items={
    "id": lb.Out("string"),
    "label": _NAME,
    "app": _NAME,
    "client_name": _NAME,
    "kind": lb.Out("string"),
    "used": lb.Out("float"),
})

#: A tool the answering server serves, with the provider that gives it and its title.
TOOL = lb.Out("table", items={
    "name": lb.Out("string"),
    "provider": lb.Out("string"),
    "title": lb.Out("string", mark="redact", nullable=True),
})

#: The Door. Every part is null when `elsewhere` holds ui's line or the settings can't be
#: read. `server` is `answers`, `nobody` or `unknown`; `served` the address the answering
#: server gives as its own; `address` the one set now, `source` where it comes from
#: (`public_url` or `tunnel`) and `edge` what stands in front of it (`tailscale`,
#: `cloudflare` or `typed`); `tunnel` is `entry`, `none` or `unreadable`, and
#: `tunnel_state` the entry's state. `tools`, `withheld` and `gates` are null unless the
#: server answers.
DOOR_PARTS = {
    "elsewhere": lb.Out("string", mark="redact", nullable=True),
    "switch": lb.Out("bool", nullable=True),
    "server": _MAYBE,
    "served": lb.Out("string", mark="redact", nullable=True),
    "address": lb.Out("string", mark="redact", nullable=True),
    "source": _MAYBE,
    "edge": _MAYBE,
    "port": lb.Out("int", nullable=True),
    "reached_ports": lb.Out("list", items=lb.Out("int"), nullable=True),
    "local_port": lb.Out("int", nullable=True),
    "tunnel": _MAYBE,
    "tunnel_state": _MAYBE,
    "last_use": LAST_USE,
    "tools": lb.Out("list", items=TOOL, nullable=True),
    "withheld": lb.Out("list", items=lb.Out("string"), nullable=True),
    "gates": lb.Out("list", items=lb.Out("string"), nullable=True),
    "faults": lb.Out("list", items=FAULT),
}
#: The Door's own keys, in the order `DOOR_PARTS` declares them.
DOOR_KEYS = tuple(DOOR_PARTS)
DOOR = {**COMMON, **DOOR_PARTS}

SIGNINS = {
    **COMMON,
    "live": lb.Out("list", items=SIGNIN),
    "ended": lb.Out("list", items=SIGNIN),
}

#: The press an act carries: 32 hex characters the page makes per press.
JOB = lb.Field("string", max=32)
#: A grant's id, as `/api/signins` gives it.
GRANT = lb.Field("string", max=64)

#: One step of an act's job: its name, `state` and failure `code`.
STEP = lb.Out("table", items={
    "step": lb.Out("string"),
    "state": lb.Out("string"),
    "code": _MAYBE,
})

#: How a press's job stands. `act` is null and `phase` `unknown` for a job this server
#: doesn't hold.
STATUS = {
    **COMMON,
    "job": lb.Out("string"),
    "act": _MAYBE,
    "phase": lb.Out("string"),
    "outcome": _MAYBE,
    "code": _MAYBE,
    "refusal": _MAYBE,
    "passed": lb.Out("bool", nullable=True),
    "failed": _MAYBE,
    "unsigned_status": lb.Out("int", nullable=True),
    "steps": lb.Out("list", items=STEP),
}
_ACTS = "moxi_connector.uipageacts"

PAGE = lb.Page(
    assets="web",
    routes=(
        lb.Route("/api/check", "act", f"{_ACTS}:check", body={"job": JOB}, returns={}),
        lb.Route("/api/door", "read", "moxi_connector.uipagehandlers:door", returns=DOOR),
        lb.Route("/api/revoke", "act", f"{_ACTS}:revoke", body={"grant": GRANT, "job": JOB},
                 returns={}),
        lb.Route("/api/shut-off", "act", f"{_ACTS}:shut_off_route", body={"job": JOB},
                 returns={}),
        lb.Route("/api/signins", "read", "moxi_connector.uipagehandlers:signins",
                 returns=SIGNINS),
        lb.Route("/api/status", "read", f"{_ACTS}:status", query={"job": JOB},
                 returns=STATUS),
    ),
)

__all__ = ["COMMON", "DOOR", "DOOR_KEYS", "DOOR_PARTS", "ERROR", "FAULT", "GRANT",
           "JOB", "LAST_USE", "PAGE", "SIGNIN", "SIGNINS", "SIGNIN_KEYS", "STATUS", "STEP",
           "TOOL", "UP"]
