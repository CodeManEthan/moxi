"""The announcement of Moxi's comms module, which moxi.modules reads.

Standard library only, and imports nothing of comms: the umbrella reads it to list the
module, dispatch `moxi comms`, offer its extras and check its contract.
"""

#: Interface 3 is interface 2 plus scoped senders (`api.send_scoped` and its reads) and
#: rings (`api.ring_chat` and its answer, `Ringing`); interface 4 is interface 3 plus
#: granted senders (`api.grant_sender`) and the teller (`api.tell`, `api.retry_told`,
#: `api.told_records`); interface 5 adds the queue owner route (`api.queue_owner`,
#: `api.tell(to_queue_owner=True)`); interface 6 adds the heads-up for an alert its
#: recipient hasn't read (`api.tell(heads_up=...)`) and `[policy] heads_up_to`; interface
#: 7 adds the operator tell, a copy and a ring in one call (`api.tell_operator`);
#: interface 8 adds the linked-chat read (`api.chat_link`) and the operator's words in a
#: message: their read (`api.operator_words`) and the `words` and `asked` keywords of
#: `api.send` and `api.check` that write them; interface 9 adds the read of the replies to
#: one message (`api.replies_to`); interface 10 is 9 plus the terminal wrapper
#: (`api.TERMINAL_WRAPPER`, `moxi comms terminal`); interface 11 is 9 plus the person
#: mark (`api.attributed`'s `person`, `api.keeps_person_mark`); interface 12 is 10 and
#: 11 together plus the ACP wrapper's host options (`api.ACP_WRAPPER_FLAGS`); interface
#: 13 is 12 plus a send-only name's message that takes replies (`api.send_as`'s
#: `replies_until`, `api.end_replies`, `api.keeps_marked_replies`, `api.replies_to`'s
#: `person`); interface 14 is 13 plus what a send that asks to steer is told
#: (`api.Recipient.steers`) and who may steer each agent (`api.Agent`'s and
#: `api.RosterRow`'s `steered_by`, `lead`, `takes_steer`).
#: Interface 15 is 14 plus `steer=` on every call that takes `interrupt=`. Interface 16 is
#: 15 plus the chat's activity (`api.chat_activity`) and where a process stands
#: (`api.session_place`).
INTERFACES = frozenset({2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16})
#: The announcement schema comms speaks: 6 adds the delivery daemon's words for a
#: person (`title`, `purpose` and `needed_by` in `DAEMONS`).
ANNOUNCES = 6
#: The module other code calls: sending, the reads, the names, `api.tokens`.
API = "moxi_comms.api"
#: What `moxi comms` runs, in process, as `main(argv, prog="moxi comms")`.
CLI = "moxi_comms.cli:main"

SUMMARY = 'Messages between coding-agent sessions, delivered into their turns.'
SHORT_SUMMARY = 'messages between agent sessions'
OPTIONAL = {
    "codex": "Codex sessions as comms agents: moxi-comms-codex launches each one "
             "through turns' Codex host, which needs the websockets package.",
    "launcher": "Headless turn outcomes and grant revocation: through launcher interface "
                "4, an adapter records each answer beside the launch's run files until "
                "the first turn error, so a queued run can distinguish completed work "
                "from a harness error. Through interface 2, comms revokes a granted "
                "sender when its launch ends. Through interface 10, the daemon asks "
                "whether a name is a seat's and whose launch a bind is: a session the "
                "launcher started as another name is refused a seat's name, and one whose "
                "launch can't be shown binds it with a mark. Without launcher no launch "
                "record is written, the grant stays until its claiming process ends or it "
                "is revoked directly, and no name is a seat's.",
    "cache": "The cold-send hold: mail to an agent whose prompt cache went cold waits for "
             "its next turn, and a cache comms cannot read refuses the send. Without it "
             "every agent reads as having no cache, gets its mail at once, and each "
             "send reports it unchecked.",
    "ui": "The comms panel, its roster of agents and its row on Home, in the browser UI shell.",
    "connector": "comms' tools in a chat app, text chat and voice mode, through the "
                 "public MCP host, and the mail waiting for them in its startup tool; it "
                 "brings the secrets extra with it, and while secrets can't redact that "
                 "line is off",
    "secrets": "The chat redaction of the mail line comms gives the connector's startup "
               "tool and of the mail a ring carries into a chat; without it that line is "
               "off and a ring carries only Moxi's notice, with no names.",
    "services": "One list of every daemon and timer: with it, a doctor row whose cure is a "
                "restart of comms' daemon names `moxi services restart comms/daemon`.",
    "memory": "Past sessions by comms name: memory keeps which name each session ran "
              "under, so an agent's list of its own past sessions follows its name from "
              "one session to the next.",
}
GATED = {"moxi-comms-codex": "codex"}
#: Each variable of comms' prefix it reads outside moxi.paths and moxi.config, and why.
INTERNAL_ENV = {
    "MOXI_COMMS_COMMAND": "wrapper stamp: the shell-formed command for this install's "
                           "comms",
    "MOXI_COMMS_NAME": "wrapper stamp: the session's chosen identity name",
    "MOXI_COMMS_SCOPE": "wrapper stamp: the session's identity scope",
    "MOXI_COMMS_GLOBAL": "wrapper stamp: the identity is the global one",
    "MOXI_COMMS_DIRECTORS": "wrapper stamp: the session's directors, those its launch "
                            "declared then the box's policy directors it takes",
    "MOXI_COMMS_POLICY_DIRECTORS": "wrapper stamp: the session's directors that only the "
                                   "box's [policy] directors gave",
    "MOXI_COMMS_STEERED_BY": "wrapper stamp: who may steer the session in the middle of "
                             "its turn, anyone, director or nobody",
    "MOXI_COMMS_LEAD": "wrapper stamp: the agent that leads a session whose launch "
                       "declared no director, for steering alone",
    "MOXI_COMMS_SOCKET": "wrapper stamp: the daemon socket the session was launched "
                         "against",
    "MOXI_COMMS_CLAIM_SOCKET": "wrapper stamp: the claim socket the session's adapter "
                               "answers",
    "MOXI_COMMS_PROJECT": "wrapper stamp and override: the session's project key",
    "MOXI_COMMS_MCP_TOKEN": "wrapper stamp: this session's token for comms' tools",
    "MOXI_COMMS_MCP_URL": "wrapper stamp: the address of comms' tools for this session",
    "MOXI_COMMS_SHELL_REACH": "wrapper stamp: off when this session's shell can't reach "
                              "comms",
    "MOXI_COMMS_MESSAGE_FILE_DIR": "wrapper stamp: cwd when this session writes its "
                                   "message files in its working folder",
    "MOXI_COMMS_OPERATOR": "wiring: the operator lane's user id for one send",
    "MOXI_COMMS_PATH_CLASS": "wrapper stamp: whether bare moxi is this install, another "
                              "install, or unavailable in the agent shell",
    "MOXI_COMMS_SECRET_": "the secrets chain's env step: one credential per variable",
    "MOXI_COMMS_MOCK_BACKEND": "test seam: the mock record's JSON store",
}
#: The variables a launcher scrubs before every launch: those comms' wrappers stamp per
#: session, for comms' tools and for who may steer it, so no session inherits another's,
#: and the operator's stamp, which belongs to the operator's own terminal and never to a
#: session. comms reads them too, so each is also in INTERNAL_ENV.
SESSION_ENV = {
    "MOXI_COMMS_LEAD": "the agent that leads this session, for steering alone",
    "MOXI_COMMS_MCP_TOKEN": "this session's token for comms' tools",
    "MOXI_COMMS_MCP_URL": "the address of comms' tools for this session",
    "MOXI_COMMS_MESSAGE_FILE_DIR": "cwd when this session writes its message files in "
                                   "its working folder",
    "MOXI_COMMS_OPERATOR": "the operator's stamp, which no session inherits",
    "MOXI_COMMS_SHELL_REACH": "off when this session's shell can't reach comms",
    "MOXI_COMMS_STEERED_BY": "who may steer this session in the middle of its turn",
}
SETTINGS = "settings.toml"
#: Provisioning at install, through the store's one opener: a comms 0.2 home whose files
#: the move refuses fails the install with the reason.
SETUP = "moxi_comms.provision:setup"
#: comms' own doctor rows: the move of comms 0.2's files into comms.db and what it left,
#: and the reserved send-only names.
DOCTOR = "moxi_comms.checks:doctor_rows"
SEGMENT = None
#: comms' whole loader over a config text alone, run by `moxi config set`, `unset` and
#: `check`, so the verb never writes a file comms would refuse.
CONFIG_CHECK = "moxi_comms.config:check_text"
#: The non-expiring expiry notices comms sends to the configured queue owner.
RESERVED_NAMES = ["comms-notices"]
#: What comms keeps, for `moxi paths comms`, the doctor's checks and `moxi uninstall
#: --purge`. comms.db is the one SQLite store; chat-address.json is the default
#: connector name's chat address, written when a chat first gives `startup` its session
#: id, and chat-address.json.lock the lock file its writes take; chat-addresses holds
#: every other listed name's address file and its lock; message-files holds the files
#: sessions write for `--message-file`, each removed when it is sent, or a day later when
#: comms names the next one; ring is the empty folder a ring runs `claude` in, which
#: holds nothing private; chat-activity is the record of the connector's calls and the
#: receipts of the mail they handed a chat, ids, names and times only, at most 1000
#: receipts and none past 14 days, with each connector process's generation lock; the
#: rest are folders a holder or an adapter makes on first use.
STORES = {
    "comms": {"root": "state", "path": "comms.db", "kind": "sqlite", "private": True,
              "retention": "keep", "rebuildable": False},
    "cards": {"root": "data", "path": "cards", "kind": "dir", "private": False,
              "retention": "keep", "rebuildable": False, "lazy": True},
    "tokens": {"root": "state", "path": "tokens", "kind": "dir", "private": True,
               "retention": "keep", "rebuildable": False, "lazy": True},
    "codex": {"root": "state", "path": "codex", "kind": "dir", "private": True,
              "retention": "keep", "rebuildable": False, "lazy": True},
    "opencode": {"root": "state", "path": "opencode", "kind": "dir", "private": True,
                 "retention": "keep", "rebuildable": False, "lazy": True},
    "chat-address": {"root": "state", "path": "chat-address.json", "kind": "file",
                     "private": True, "retention": "keep", "rebuildable": False,
                     "lazy": True},
    "chat-address-lock": {"root": "state", "path": "chat-address.json.lock",
                          "kind": "file", "private": True, "retention": "keep",
                          "rebuildable": True, "lazy": True},
    "chat-activity": {"root": "state", "path": "chat-activity", "kind": "dir",
                      "private": True, "retention": "14d", "rebuildable": False,
                      "lazy": True},
    "chat-addresses": {"root": "state", "path": "chat-addresses", "kind": "dir",
                       "private": True, "retention": "keep", "rebuildable": False,
                       "lazy": True},
    "message-files": {"root": "cache", "path": "message-files", "kind": "dir",
                      "private": True, "retention": "1d", "rebuildable": False,
                      "lazy": True},
    "ring": {"root": "state", "path": "ring", "kind": "dir", "private": False,
             "retention": "keep", "rebuildable": True, "lazy": True},
    "wakes": {"root": "state", "path": "wakes.json", "kind": "file", "private": True,
              "retention": "keep", "rebuildable": False, "lazy": True},
    "wakes-lock": {"root": "state", "path": "wakes.json.lock", "kind": "file",
                   "private": True, "retention": "keep", "rebuildable": True,
                   "lazy": True},
}
#: The delivery daemon, which `moxi install comms` writes as a unit through the core's
#: writer.
#: Its socket is the loopback port of comms' tools, `[mcp] port`: the supervisor holds it
#: while the daemon restarts, so a session that calls in that gap waits instead of being
#: refused, and no other local user can take the port meanwhile. The daemon still starts
#: at login and after a crash (`start = "login"`): adapters, wrappers and the CLI reach it
#: on its Unix socket, which nothing activates.
DAEMONS = {"daemon": {"command": "moxi-comms-daemon", "doc": "the delivery daemon",
                      "title": "Comms delivery daemon",
                      "purpose": "Delivers messages between agent sessions and serves "
                                 "Comms' tools to live sessions.",
                      "needed_by": "Messages between sessions wait and sessions lose "
                                   "Comms' tools until it runs again.",
                      "socket": {"setting": "mcp.port", "addresses": ["127.0.0.1"],
                                 "start": "login"}}}
#: The daemon's health: whether it answers on its socket, and its tools' endpoint.
HEALTH = {"daemon": "moxi_comms.checks:health"}
#: What the daemon may cost at idle, `moxi doctor --costs`: the HTTP app of comms' tools
#: adds about 53 MB and one listening descriptor to a daemon of about 21 MB and 14, and
#: no wakeups. Descriptors grow by one per live binding and by keep-alives that close
#: after 5 s, so 64 holds about 45 live sessions.
BUDGETS = {"idle_cpu": 0.01, "rss": "150M", "fds": 64}
#: comms' page server, which the browser UI shell starts. Nothing here imports it.
PAGE = "moxi_comms.page:PAGE"
#: What comms offers the browser UI shell: its panel, the roster any home view or page
#: may place, its row on Home, which says how much mail waits for names no session
#: holds and, on the desk, which asks to the operator it counts, its facts for Home, which
#: say which names wait on the operator's reply, its feed of asks on Home's right side,
#: and its send box, which any page may place for one address (desk only).
COMPONENTS = {
    "page": {"script": "page.js", "title": "Comms", "contract": 1, "place": "page",
             "group": "daily", "order": 40,
             "doc": "Who can be messaged, and who waits on whom"},
    "roster": {"script": "roster.js", "title": "Agents", "contract": 1, "place": "block",
               "home": True, "doc": "Names held by live sessions, and standing names"},
    "mail": {"script": "mail.js", "title": "Comms", "contract": 1, "place": "block",
             "home": True, "home_as": "row", "order": 200,
             "doc": "Mail waiting for names no session runs, and the asks to you it counts"},
    "panel-feed": {"script": "panel-feed.js", "title": "Comms", "contract": 1,
                   "place": "block", "panel": "right", "order": 200, "icon": "mail",
                   "doc": "Asks to you, for the feed on Home's right side"},
    "send": {"script": "send.js", "title": "Message", "contract": 1, "place": "block",
             "doc": "A message to one address as the operator, checked before it is sent",
             "attributes": {
                 "to": {"type": "string", "required": True,
                        "doc": "the address the message goes to, a qualified name"},
                 "session": {"type": "string",
                             "doc": "the session id that holds the address, so the check "
                                    "can say when that session is working"},
             }},
    "session-facts": {"script": "session-facts.js", "title": "Comms", "contract": 1,
                      "place": "block", "home": True, "home_as": "facts",
                      "about": "session", "order": 300,
                      "doc": "Which names wait on your reply, for the sessions on Home"},
    "project-facts": {"script": "project-facts.js", "title": "Comms",
                      "doc": "Which of the opened project's agents no session holds, for the "
                             "Projects page",
                      "contract": 1, "place": "inline",
                      "attributes": {"projects": {"type": "string",
                                                  "doc": "the projects the page holds, JSON"},
                                     "open": {"type": "string",
                                              "doc": "the key of the opened project"}}},
}
