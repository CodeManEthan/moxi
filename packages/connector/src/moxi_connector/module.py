"""The announcement of Moxi's connector module, which moxi.modules reads.

Standard library only, and imports nothing of the connector: the umbrella reads it to list
the module, offer its extras and check its contract.

The connector is the public MCP door for chat apps: one HTTPS address, its own
sign-in, and the tools other modules provide through the group
`moxi.connector.providers` (`moxi_connector.provider`). It is off until its switch is on.
"""

#: Schema 5 adds a daemon's Windows stop command; schema 6 a unit's `title`, `purpose` and,
#: for a daemon, `needed_by`.
ANNOUNCES = 6

#: Interface 1, `moxi_connector.provider`: what a module gives to serve its tools, and the
#: one part of the connector a provider reaches. Interface 2 is interface 1 plus a
#: provider's section of `startup` (`Section`, `Reading`, `Provider.section`,
#: `SECTION_KINDS`). Interface 3 is interface 2 plus the calling chat's session id handed
#: to a provider and a provider's note above the sections (`Provider.on_chat_session`,
#: `Provider.note`, `NOTE_MAX_CHARS`). Interface 4 adds keyed sections, the shared
#: identifier validator and portable filename mapping. Interface 5 adds `filekit`, the
#: path rules, safe read, walk and word search of the chat's file tools. Interface 6 lets
#: a section of any kind be keyed and adds `Provider.on_identified_session`, which takes
#: the call's identifier with the chat's session id. Interface 7 adds `Ctx.tracks()` and
#: `Ctx.did()`, the effects a restart reports for a cut call. Interface 8 adds a grant's
#: identity (`Ctx.grant_identity`, `Provider.identity`, `Provider.on_identities`,
#: `Provider.check_identity`, `Provider.on_chat_session_as`, `Section.read_as`).
#: Interface 9 adds `Provider.reply_key` and `Provider.reply_line`.
#: Interface 10 adds `SESSION_WORDS`, what a provider may answer of a session id it took.
#: Interface 11 hands a chat's session id by the calling grant to a provider that declares
#: `identity`: `on_chat_session_as(session, identity)` when the grant names an identity and
#: the provider declares one, otherwise `on_identified_session` or else `on_chat_session`;
#: and, when the grant names none, `on_identified_session` when declared, otherwise
#: `on_chat_session_as(session, None)` or else `on_chat_session`. `on_chat_session_as` may
#: answer False, read as not taken. A provider that does not declare `identity` is handed
#: the id as before. A provider that has the connector only through an extra reaches it
#: through
#: `moxi.modules.load("connector", interface=N).api`, and never imports it at its own
#: import time.
INTERFACES = frozenset({
    1,
    2,
    3,
    4,
    5,
    6,
    7,
    8,
    9,
    10,
    11,
})
API = "moxi_connector.provider"
#: `moxi connector`: on, off, status, check, log, code, key, grants and revoke.
CLI = "moxi_connector.cli:main"
#: The few words the Modules page shows after the module's name.
SHORT_SUMMARY = "an MCP server for the Claude apps"
SUMMARY = ("The public MCP door for chat apps: the listener, the sign-in, the address and "
           "the tools other modules provide.")
OPTIONAL = {
    "tunnel": "The public address, from Tailscale Funnel or a Cloudflare named tunnel",
    "secrets": "Layered startup instructions, scanned for credentials and personal data",
    "ui": "The connector page in the browser UI shell: whether the door is open and working, "
          "today's calls, who is signed in, who was turned away and what it offers, with Shut "
          "off, Revoke and Check again",
}
GATED = {}
#: The connector reads no variable of its prefix: no setting declares one.
INTERNAL_ENV = {}
#: The config schema, governing CONFIG/connector/config.toml.
SETTINGS = "settings.toml"
#: The module's whole loader over a config text: the schema, then the public URL, the
#: port, the redirect URIs and the sign-in's lifetime.
CONFIG_CHECK = "moxi_connector.settings:check"
SETUP = None
SEGMENT = None
#: The connector's page server, which the browser UI shell starts. Nothing here imports it.
PAGE = "moxi_connector.uipage:PAGE"
#: The page, among the setup pages after Services.
COMPONENTS = {
    "page": {"script": "page.js", "title": "Connector", "contract": 1, "place": "page",
             "group": "setup", "order": 40,
             "doc": "Whether the door chat apps reach Moxi through is open and working, today's "
                    "calls, who is signed in, who was turned away and what it offers; Shut off, "
                    "Revoke and Check again"},
}
#: The door, behind its switch. Its socket unit holds 127.0.0.1:<port> while the process
#: restarts, so a request in that gap waits in the backlog and no other local user can
#: bind the port and collect bearer tokens. It starts at login while the switch is on.
#: `title`, `purpose` and `needed_by` are the words the services page shows; they are in
#: no unit file and no digest.
DAEMONS = {
    "server": {
        "command": "moxi-connector-server",
        "doc": "the public MCP door for chat apps",
        "title": "Connector door",
        "purpose": "Serves the public MCP door that chat apps reach this computer's tools "
                   "through.",
        "needed_by": "Chat apps get no answer from the connector's tools until it runs "
                     "again.",
        "socket": {
            "addresses": ["127.0.0.1"],
            "setting": "port",
            "start": "login",
        },
        "stop_command": "moxi-connector-stop",
        "switch": "enabled",
    },
}
#: The door's health: its control socket answers `status` within 2 s.
HEALTH = {"server": "moxi_connector.checks:health"}
#: The connector's doctor rows: the switch, the process, the address, the port, the edge,
#: the providers, the mint gate, the grants and each provider's own. While the switch is
#: off they are quiet but for a tunnel entry forwarding to the port nothing holds.
DOCTOR = "moxi_connector.doctor:rows"
#: What the door may cost at idle, `moxi doctor --costs`. Measured with no provider: about
#: 76 MB and 8 descriptors after start, and no measurable CPU over 90 s while it woke
#: every 30 s to read its origin. A provider adds its own (comms' a daemon client: one
#: socket and its reader); descriptors grow by one per open request (at most 32) and by
#: keep-alives, closed after 5 s.
BUDGETS = {"idle_cpu": 0.01, "rss": "150M", "fds": 64}
#: What the connector keeps, for `moxi paths connector`, the doctor's checks and `moxi
#: uninstall --purge`: the call log, a file per UTC day, and the sign-in's grants. Each is
#: made by its first write, and neither can be made again.
STORES = {
    "calls": {"root": "state", "path": "calls", "kind": "dir", "private": True,
              "retention": "keep", "rebuildable": False, "lazy": True},
    "grants": {"root": "state", "path": "grants", "kind": "dir", "private": True,
               "retention": "keep", "rebuildable": False, "lazy": True},
}
