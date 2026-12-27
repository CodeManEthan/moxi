"""turns' page: the routes its page server answers, declared as data.

    POST /api/answer        answer one interaction from the desk
    POST /api/answer-phone  answer one interaction through the phone's confirmed act
    GET  /api/answer-status the result of a confirmed phone answer
    GET  /api/asks          every open interaction, those Moxi can't answer too
    POST /api/cancel        cancel one running ACP turn
    GET  /api/chat          one live ACP session's in-memory chat changes
    GET  /api/events        the sessions, interactions and open-chat stream
    GET  /api/hooks         kept OpenCode hook results for one session
    GET  /api/interactions  open interactions Moxi can answer, across live sessions
    POST /api/interrupt     cancel, then deliver a message for the next turn
    POST /api/next          deliver a message for the next turn
    GET  /api/options       one ACP agent's picker definitions
    POST /api/options/set   set one picker through the ACP agent
    POST /api/release       release a self-started turn with no known idle signal
    POST /api/send          steer where offered, otherwise deliver
    GET  /api/sessions      every session turns can reach, with the server's `now`
    GET  /api/shells        running Codex shell tails for one live session

Every act goes through turns' endpoint, so turns remains the one way into a session.

The state routes answer from the live list `moxi_turns.pagereader` keeps in the page
server's process; `pagehandlers` starts it on the page's first read or subscribe. The
phone reaches the stream, chat and interactions reads and only the confirmed answer act.
`/api/interactions`, its topic and the chat hold only the interactions Moxi can answer;
`/api/asks`, which the phone doesn't reach, holds every open one, a Claude Code permission
prompt or question too, whose text the endpoint keeps only in its memory.
`cwd` and `home` are marked `path`; text the agent or the person writes is marked `scrub`
or `redact` according to its shape. Whatever holds or repeats a tool's input or output is
marked `redact`: the input itself, a call's title, paths and content, and the names of a
permission's options.

The page's assets are what the repository's web build writes from `packages/turns/web/`
into this package's `web/`: `page.js`, the panel, and its build stamp.

The browser UI shell starts the page server on the first request for turns' page, and
loopback stops it when it has been idle. Only that server and loopback's export command
import this module, each in a process of its own: nothing in turns' announcement, API,
CLI or console scripts does. turns' distribution doesn't require ui, which comes with the
`ui` extra, so this module reaches loopback, ui's page-server base, only through
`moxi.modules.load("ui", ...)` and raises `ImportError` when that fails.
"""

from __future__ import annotations

from moxi import modules

_ui = modules.load("ui", interface=3)
if not _ui.ok:
    raise ImportError(f"turns' page needs the ui module: {_ui.reason}")
lb = _ui.api.loopback

_TEXT = lb.Out("string")
_MAYBE = lb.Out("string", nullable=True)
_FLAG = lb.Out("bool")
_WHEN = lb.Out("float")
_MAYBE_WHEN = lb.Out("float", nullable=True)

#: The last `session.ready` the endpoint raised: its `source` (`startup`, `resume`,
#: `clear`, `compact`, or null when the harness did not say), the `session_id` it was
#: raised for, and `at`, wall-clock seconds.
READY = lb.Out("table", nullable=True, items={"source": _MAYBE, "session_id": _MAYBE,
                                              "at": _MAYBE_WHEN})

#: One OpenCode refusal turns' plugin kept. Only its text is marked for redaction.
HOOK_RESULT = lb.Out("table", items={
    "at": _WHEN,
    "harness": _TEXT,
    "session_id": _TEXT,
    "agent_id": _MAYBE,
    "event": _TEXT,
    "tool": _TEXT,
    "tool_use_id": _TEXT,
    "outcome": _TEXT,
    "text": lb.Out("string", mark="redact"),
    "text_bytes": lb.Out("int"),
})

#: One observation of a session, `facts()`: null until the first read answers.
#: `session_id` is the id the reading was taken under; `turn_started_at` is the open
#: turn's start, null when no turn is open and while an open turn waits for its tie.
#: `agents` is the count of busy subagents, null when they could not be listed; `draft`
#: is true for a draft in the prompt box, false for an empty box, and null when the box
#: was not read; `at` is the read's wall-clock time. `ended_at` is when the session's last
#: turn ended, as its endpoint keeps it, null before the first end at this session id or
#: from an endpoint that does not keep it. `live_error` says why the live part did not
#: read: `timeout` (the session did not answer in time) or `failed`; null when it did.
FACTS = lb.Out("table", nullable=True, items={
    "session_id": _MAYBE,
    "turn_number": lb.Out("int"),
    "turn_open": _FLAG,
    "turn_started_at": _MAYBE_WHEN,
    "agents": lb.Out("int", nullable=True),
    "draft": lb.Out("bool", nullable=True),
    "stale": _FLAG,
    "ready": READY,
    "at": _WHEN,
    "ended_at": _MAYBE_WHEN,
    "live_error": _MAYBE,
    "interactions": lb.Out("int", nullable=True),
})

#: One subagent, teammate or background shell, as `agents()` gives it.
AGENT = lb.Out("table", items={
    "id": _TEXT,
    "kind": _TEXT,
    "state": _TEXT,
    "final": lb.Out("bool", nullable=True),
    "description": lb.Out("string", mark="redact", nullable=True),
    "parent_id": _MAYBE,
})

#: `agents()`: null until the first read answers, and always null on a session whose
#: capabilities lack `agents`.
AGENTS = lb.Out("table", nullable=True, items={
    "entries": lb.Out("list", items=AGENT),
    "complete": _FLAG,
})

#: One running Codex shell. `id` is its process id; `tail` is the newest output kept in
#: memory, null before output arrives; `tail_cut` says older output was discarded; and
#: `tail_at` is when the newest output arrived, null before any did.
SHELL = lb.Out("table", items={
    "id": _TEXT,
    "tail": lb.Out("string", mark="redact", nullable=True),
    "tail_cut": _FLAG,
    "tail_at": _MAYBE_WHEN,
})

SHELLS = {
    "entries": lb.Out("list", items=SHELL),
    "complete": _FLAG,
}

SHELLS_QUERY = {
    "harness": lb.Field("string"),
    "session": lb.Field("string"),
}

#: One session. `key` is its endpoint's name, `<harness>-<nonce>`, fixed for the
#: endpoint's life. The fields from `harness` to `trouble` are its `session` answer and its
#: hello's capabilities, refreshed at each scan; `facts` and `agents` are read again at
#: least every 30 s; `read_error` is a fixed sentence when its watch or its last facts or
#: agents read failed, null when none did: with a read failed, the reason it failed, one
#: per kind of failure. `ended_at` is when the session's last turn ended, sent only while
#: the latest facts show no turn open: the endpoint's own `facts.ended_at`, else the page
#: server's wall-clock time when its watch saw that turn end at that same session id and
#: turn number, else null. `typed_name` is the name the person typed for the session in
#: the harness (Claude Code's `--name` or `/rename`), null when there is none or it can't
#: be read. `has_box` is true when turns reads the harness's prompt box, so `facts.draft` can
#: be true for a draft; on the other harnesses `draft` is false, or true for a box turns
#: can't read (an OpenCode window's). `unread_since` is
#: the page server's wall-clock time when a run of unread readings began (a facts or
#: agents read failed, or the facts reading has `agents` null), null when none runs.
#: `asks` is the ids of the session's open interactions, those Moxi can't answer too (a
#: Claude Code permission prompt or question), as `/api/asks` gives them; it changes at
#: every open and close. It is null on a session whose capabilities lack `interactions`,
#: and marked `redact`, so the phone always gets null, as it would from a turns without
#: the field.
SESSION = lb.Out("table", items={
    "key": _TEXT,
    "harness": _TEXT,
    "pid": lb.Out("int", nullable=True),
    "session_id": _MAYBE,
    "cwd": lb.Out("string", mark="path", nullable=True),
    "started": _MAYBE_WHEN,
    "capabilities": lb.Out("list", items=_TEXT),
    "endpoint_version": _MAYBE,
    "mod_version": _MAYBE,
    "transport": _MAYBE,
    "trouble": lb.Out("string", mark="redact", nullable=True),
    "facts": FACTS,
    "agents": AGENTS,
    "read_error": _MAYBE,
    "ended_at": _MAYBE_WHEN,
    "has_box": _FLAG,
    "unread_since": _MAYBE_WHEN,
    "typed_name": lb.Out("string", mark="redact", nullable=True),
    "asks": lb.Out("list", items=_TEXT, mark="redact", nullable=True),
})

#: The list. `listed` is false until the page server's first scan for sessions has
#: finished; `detail` is null unless the last scan failed; `home` is the page server's
#: home folder, so the page can write a folder in `~` form; `sessions` is newest first.
#: `reach` is what this machine can show, null until its first read answers: `claude` is
#: `start` (a Claude Code session started by hand runs with turns), `setup` (`moxi install
#: turns` would make it so), `absent` (Claude Code was not found when turns was
#: installed), or null when that can't be told or the install would not fix it; `codex`
#: says whether launched Codex sessions can run under turns' host.
REACH = lb.Out("table", nullable=True, items={"claude": _MAYBE, "codex": _FLAG})

LIST = {
    "listed": _FLAG,
    "harness_names": lb.Out("table", items=_TEXT),
    "detail": _MAYBE,
    "home": lb.Out("string", mark="path"),
    "reach": REACH,
    "sessions": lb.Out("list", items=SESSION),
}

TOPIC = "sessions"
CHAT_TOPIC = "chat"
INTERACTIONS_TOPIC = "interactions"

#: A file a tool call names. An agent takes it from the call's input, so the phone gets
#: null in place of the path.
LOCATION = lb.Out("table", items={"path": lb.Out("string", mark="redact")})
#: One interaction's fields, shared by its own rows and the chat item that holds it. A
#: permission's `title` is the kind of its call in plain words, and `detail.title` and the
#: options' names are the agent's own, which can hold the call's input. A question's
#: `title` and `schema` are what the person answers, so the phone gets both.
_INTERACTION_FIELDS = {
    "interaction": _TEXT,
    "session_id": _MAYBE,
    "agent_id": _MAYBE,
    "kind": _TEXT,
    "title": lb.Out("string", mark="scrub"),
    "detail": lb.Out("table", items={
        "title": lb.Out("string", mark="redact", nullable=True),
        "kind": _MAYBE,
        "locations": lb.Out("list", items=LOCATION),
        "rawInput": lb.Out("string", mark="redact", nullable=True),
    }),
    "options": lb.Out("list", items=lb.Out("table", items={
        "option": _TEXT, "name": lb.Out("string", mark="redact"), "kind": _TEXT,
    })),
    "schema": lb.Out("string", mark="scrub", nullable=True),
    "turn_id": _MAYBE,
    "opened_at": _WHEN,
    "closed_at": _MAYBE_WHEN,
    "how": _MAYBE,
    "by": _MAYBE,
}
#: The desk's open interaction list also names the owning endpoint.
INTERACTION = lb.Out("table", items={
    **_INTERACTION_FIELDS,
    "session_key": lb.Out("string", mark="redact"),
})

#: One chat item. A tool call's `content` holds only its output's text; when the agent's
#: content holds anything else (an edit's diff, a block written before the call ran),
#: `whole_content` is that content as the agent gave it, and null when it doesn't. The
#: phone gets null in place of both, so it has the call's kind and status alone.
CHAT_ITEM = lb.Out("table", items={
    "id": _TEXT,
    "cursor": lb.Out("int"),
    "kind": _TEXT,
    "at": _WHEN,
    "role": _MAYBE,
    "text": lb.Out("string", mark="scrub", nullable=True),
    "state": _MAYBE,
    "reason": lb.Out("string", mark="scrub", nullable=True),
    "by": _MAYBE,
    "session_id": _MAYBE,
    "agent_id": _MAYBE,
    "turn_id": _MAYBE,
    "delivery": _MAYBE,
    "event": _MAYBE,
    "title": lb.Out("string", mark="redact", nullable=True),
    "tool_kind": _MAYBE,
    "status": _MAYBE,
    "input": lb.Out("string", mark="redact", nullable=True),
    "content": lb.Out("string", mark="redact", nullable=True),
    "whole_content": lb.Out("string", mark="redact", nullable=True),
    "locations": lb.Out("list", items=LOCATION),
    "plan": lb.Out("string", mark="scrub", nullable=True),
    "interaction": lb.Out("table", nullable=True, items=_INTERACTION_FIELDS),
    "collapsed": lb.Out("bool", nullable=True),
})

CHAT = {
    "session": _MAYBE,
    "items": lb.Out("list", items=CHAT_ITEM),
    "cursor": lb.Out("int"),
    "turn_self_started": _FLAG,
}

ANSWER_BODY = {
    "session": lb.Field("string", max=256),
    "interaction": lb.Field("string", max=256),
    "option": lb.Field("string", required=False, max=256),
    "action": lb.Field("string", required=False, max=32),
    "content": lb.Field("string", required=False, max=65536),
}
MESSAGE_BODY = {
    "session": lb.Field("string", max=256),
    "text": lb.Field("string", max=262144),
}
SESSION_BODY = {"session": lb.Field("string", max=256)}
OPTIONS = {"options": lb.Out("list", items=lb.Out("string", mark="scrub"))}

#: The hook-results read accepts absent and unknown words so it can answer an empty list.
HOOKS_QUERY = {key: lb.Field("string", required=False)
               for key in ("harness", "session_id", "since")}


def _target(name: str) -> str:
    return f"moxi_turns.pagehandlers:{name}"


#: What the page server may hold before ui's doctor warns. Measured in a test shell on
#: Linux (Python 3.14), with the list read six times and the stream open while each fake
#: session ran a turn, then left idle for 15 s: RSS 37 MB and 9 open fds with no session,
#: 39 MB and 19 fds with 5, 41 MB and 49 fds with 20. Each session holds two connections
#: (its watch, and its facts and agents reads), so the fds grow by two a session. The RSS
#: is about twice the most seen; the fds leave room for about 55 sessions.
BUDGET = {"rss": "80M", "fds": 128}

PAGE = lb.Page(
    assets="web",
    budget=BUDGET,
    routes=(
        # keep-sorted start
        lb.Route("/api/answer", "act", _target("answer"), body=ANSWER_BODY,
                 returns={"taken": _FLAG}),
        lb.Route("/api/answer-phone", "act", _target("answer_phone"), body=ANSWER_BODY,
                 returns={}, confirmed=True, status="/api/answer-status", gateway=True),
        lb.Route("/api/answer-status", "read", _target("answer_status"),
                 query={"job": lb.Field("string", max=64)},
                 returns={"taken": lb.Out("bool", nullable=True)}, gateway=True),
        lb.Route("/api/asks", "read", _target("asks"),
                 returns={"asks": lb.Out("list", items=INTERACTION)}),
        lb.Route("/api/cancel", "act", _target("cancel"), body=SESSION_BODY,
                 returns={"result": _TEXT}),
        lb.Route("/api/chat", "read", _target("chat"),
                 query={"session": lb.Field("string", max=256),
                        "since": lb.Field("int", required=False)},
                 returns=CHAT, gateway=True),
        lb.Route("/api/events", "read", _target("events"), stream=True,
                 topics={CHAT_TOPIC: lb.Out("list", items=lb.Out("table", items=CHAT)),
                         INTERACTIONS_TOPIC: lb.Out("list", items=INTERACTION),
                         TOPIC: lb.Out("table", items=LIST)}, gateway=True),
        lb.Route("/api/hooks", "read", _target("hooks"), query=HOOKS_QUERY,
                 returns={"records": lb.Out("list", items=HOOK_RESULT)}),
        lb.Route("/api/interactions", "read", _target("interactions"),
                 returns={"interactions": lb.Out("list", items=INTERACTION)}, gateway=True),
        lb.Route("/api/interrupt", "act", _target("interrupt"), body=MESSAGE_BODY,
                 returns={"delivery": _MAYBE, "state": _TEXT}),
        lb.Route("/api/next", "act", _target("next_turn"), body=MESSAGE_BODY,
                 returns={"delivery": _MAYBE, "state": _TEXT}),
        lb.Route("/api/options", "read", _target("options"),
                 query={"session": lb.Field("string", max=256)},
                 returns=OPTIONS),
        lb.Route("/api/options/set", "act", _target("option_set"), body={
            "session": lb.Field("string", max=256),
            "config_id": lb.Field("string", max=256),
            "value": lb.Field("string", max=65536),
        }, returns={"taken": _FLAG}),
        lb.Route("/api/release", "act", _target("release"), body={
            "session": lb.Field("string", max=256),
            "turn_id": lb.Field("string", max=256),
        }, returns={"taken": _FLAG}),
        lb.Route("/api/send", "act", _target("send"), body=MESSAGE_BODY,
                 returns={"delivery": _MAYBE, "state": _TEXT}),
        lb.Route("/api/sessions", "read", _target("sessions"),
                 returns={"now": _WHEN, **LIST}),
        lb.Route("/api/shells", "read", _target("shells"), query=SHELLS_QUERY,
                 returns=SHELLS),
        # keep-sorted end
    ),
)

__all__ = [
    # keep-sorted start
    "AGENT",
    "AGENTS",
    "ANSWER_BODY",
    "BUDGET",
    "CHAT",
    "CHAT_ITEM",
    "CHAT_TOPIC",
    "FACTS",
    "HOOKS_QUERY",
    "HOOK_RESULT",
    "INTERACTION",
    "INTERACTIONS_TOPIC",
    "LIST",
    "OPTIONS",
    "PAGE",
    "REACH",
    "READY",
    "SESSION",
    "SHELL",
    "SHELLS",
    "SHELLS_QUERY",
    "TOPIC",
    # keep-sorted end
]
