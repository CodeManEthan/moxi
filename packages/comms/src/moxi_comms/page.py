"""comms' page: the routes its page server answers, declared as data.

    GET /api/roster   who can be messaged, one row per address, and the mail waiting per
                      name, with the server's `now` and local date
    GET /api/events   the `roster` stream, with the latest message id when there is one
    GET /api/mail     Home's Comms row: the names with mail waiting that no session holds
    GET /api/messages one day's messages, newest first, each with its rows in the books,
                      and how many messages came before that day
    GET /api/mail-state  what the agent rows need beyond the roster: each address's
                      rows in the books, the asks that wait for the operator's reply,
                      open asks by recipient, and each address's newest message
    GET /api/queue    one address's messages in the books' queue, oldest first, each
                      with that address's row first
    GET /api/thread   the messages between two addresses, or by or to one, oldest
                      first, and on a refresh the newer ones and the rows in the books
                      of every recipient shown
    GET /api/name-of  the names comms bound to one session id, one per span of time the
                      session held one, newest first
    GET /api/senders  who mailed one address over a span of time, with a count each, and
                      how many messages it wrote then
    GET /api/notices  expired recipient copies the queue owner must handle, newest first
    POST /api/check   every check a send makes, as the operator, posting nothing
    POST /api/send    one message to one address, posted as the operator
    POST /api/take-back  a message the operator sent, withdrawn from every recipient
                      that hasn't had it

The roster and its stream answer from `api.roster_rows()`, which `moxi comms agents
--json` prints, and the `Roster` it was joined from; the mail read from one
`api.roster()`. The message reads ask the daemon nothing: they read comms' record and
books in the page server's process on connections that can't write (`pagereads`), so
they answer with the daemon down. `/api/roster`'s `today` is the page server's local date, `YYYY-MM-DD`,
which the page words a day against. The topic leaves that date out and includes the
record's latest message id when there is one, so it can signal a change to the feed even
when the roster rows and waiting mail stay the same. The acts run the send verb's own
path as the operator's lane in the page server's process (`pageacts`). They answer with
the outcome and refusal code, and a send that answers a message with what the module that
keeps questions said of that reply (`reply_notes`). No act is the gateway's. `/api/mail` is the one route the gateway
reaches: it holds names, counts and times, and no message text or path, so it
carries no mark. Every message's `text` is marked `redact`.

The browser UI shell starts the page server on the first request for comms' page, and
loopback stops it when it has been idle. Only that server and loopback's export command
import this module, each in a process of its own: nothing in comms' announcement, API,
CLI or console scripts does. comms' distribution doesn't require ui, which comes with the
`ui` extra, so this module reaches loopback, ui's page-server base, only through
`moxi.modules.load("ui", ...)` and raises `ImportError` when that fails.
"""

from __future__ import annotations

from moxi import modules

from .machine_line import POSTURES
from .record import MAX_CONTENT_LENGTH

_ui = modules.load("ui", interface=3)
if not _ui.ok:
    raise ImportError(f"comms' page needs the ui module: {_ui.reason}")
lb = _ui.api.loopback

#: One address as the page sends it: `api.RosterRow`'s fields. A standing row has no
#: binding, so its binding's fields are null, and a live row's session fields are null
#: when the daemon couldn't say. `cache` is `api.CacheFact`'s `{kind, until}`: `warm` or
#: `cold`, and when it goes or went cold, epoch seconds, whole; null for a standing row,
#: any other read and a box without the cache module. `holder` is a send-only name's
#: (`module`, `program`, or null for one an older comms kept), null for any other. `via`
#: is comms' words for a live row's binding when its kind says what it is (the
#: connector's, while the connector module is installed), null for any other row.
ROW = lb.Out("table", items={
    "qualified": lb.Out("string"),
    "name": lb.Out("string"),
    "scope": lb.Out("string", nullable=True),
    "live": lb.Out("bool"),
    "kind": lb.Out("string", nullable=True),
    "module": lb.Out("string", nullable=True),
    "tier": lb.Out("string", nullable=True),
    "adapter": lb.Out("string", nullable=True),
    #: The harness a live row's adapter kind is a session of (`claude`, `codex` or
    #: `opencode`), as comms' kinds declare it; null for a person kind, a kind this comms
    #: doesn't accept and a standing row. The page server adds it to the row.
    "harness": lb.Out("string", nullable=True),
    "directors": lb.Out("list", items=lb.Out("string")),
    "session_id": lb.Out("string", nullable=True),
    "bound_at": lb.Out("float", nullable=True),
    "awaiting": lb.Out("list", items=lb.Out("string")),
    "cache": lb.Out("table", nullable=True, items={
        "kind": lb.Out("string"),
        "until": lb.Out("float"),
    }),
    "holder": lb.Out("string", nullable=True),
    "via": lb.Out("string", nullable=True),
    #: The part of `directors` only the box's `[policy] directors` gave.
    "policy_directors": lb.Out("list", items=lb.Out("string")),
    #: Why a live row's seat name is bound with no launch of that seat; null otherwise.
    "seat_mark": lb.Out("table", nullable=True, items={
        "seat": lb.Out("string"),
        "reason": lb.Out("string"),
    }),
})

#: The rows and how they stand: `state` is `up`, `offline` or `error`; `detail` is null
#: unless `error`. `waiting` is every name with mail queued, bound or not, oldest `since`
#: first: its count and its oldest message's time, epoch seconds. Both lists are empty
#: unless `state` is `up`.
ROSTER = {
    "state": lb.Out("string"),
    "detail": lb.Out("string", nullable=True),
    "rows": lb.Out("list", items=ROW),
    "waiting": lb.Out("list", items=lb.Out("table", items={
        "qualified": lb.Out("string"),
        "count": lb.Out("int"),
        "since": lb.Out("float"),
    })),
}

#: Home's Comms row: the names with mail waiting that no live session holds, oldest
#: `since` first. `name` is the part before `@`, or the qualified name when two names
#: here share it; `since` is the oldest waiting message's time, in epoch seconds.
#: `state` and `detail` are as `ROSTER`'s.
MAIL = {
    "state": lb.Out("string"),
    "detail": lb.Out("string", nullable=True),
    "waiting": lb.Out("list", items=lb.Out("table", items={
        "qualified": lb.Out("string"),
        "name": lb.Out("string"),
        "count": lb.Out("int"),
        "since": lb.Out("float"),
    })),
}

#: One recipient's row of a message in the books. `state` is the queue row's
#: `waiting` (nothing holds it yet), `handed` or `in_digest` (in its session, read when
#: the turn ends), or the reason the message left the queue undelivered: `withdrawn`,
#: `expired` or `reserved`. `held` is the queue row's hold for the next turn; `takeable`
#: says the row has never been in a digest, so its author can still take it back. A
#: recipient with no row has had the message.
DELIVERY = lb.Out("table", items={
    "qualified": lb.Out("string"),
    "state": lb.Out("string"),
    "held": lb.Out("bool"),
    "takeable": lb.Out("bool"),
})

#: The body the page shows. `text` is the prose after taking off line zero and a
#: valid closing words line. `said` and `asked` carry the separate quotes and question
#: for the page to label after the prose. Both are null when the prose already says
#: the same words and there is no question, or when there is no valid words line.
_MESSAGE_BODY = {
    "text": lb.Out("string", mark="redact"),
    "said": lb.Out("list", mark="redact", nullable=True, items=lb.Out("string")),
    "asked": lb.Out("string", mark="redact", nullable=True),
}

#: One message as every message read sends it. `message_id` and `reply_to` are strings
#: of digits, which the browser never does arithmetic on; `at` is the record's time,
#: epoch seconds. `author` is the attribution's qualified name and `author_tier` its tier
#: (`operator` is the operator, whatever name the directory gives the operator). `to` is the
#: recipient tags as line zero writes them. The body uses the fields above.
#: `withdrawn` says the record marks it withdrawn; `rows` are its rows in the books, by
#: qualified name.
MESSAGE = lb.Out("table", items={
    "message_id": lb.Out("string"),
    "at": lb.Out("float"),
    "author": lb.Out("string"),
    "author_tier": lb.Out("string"),
    "to": lb.Out("list", items=lb.Out("string")),
    "posture": lb.Out("string", nullable=True),
    "reply_to": lb.Out("string", nullable=True),
    **_MESSAGE_BODY,
    "withdrawn": lb.Out("bool"),
    "rows": lb.Out("list", items=DELIVERY),
})

#: `/api/messages`: the messages of `day` (a local date, `YYYY-MM-DD`) below the query's
#: `before`, newest first, at most `limit`; `more`, how many of the day's are below the
#: last one sent; `earlier`, the messages before the day, or null when there are none:
#: how many, the local day of the newest, the oldest one's time, and `before`, the
#: cursor (a message id, as a string) whose read with that `day` lists them.
#: `today` is the page server's local date. `state` is `up` or `error`, `detail` null
#: unless `error`; an error answers no message.
MESSAGES = {
    "state": lb.Out("string"),
    "detail": lb.Out("string", nullable=True),
    "today": lb.Out("string"),
    "day": lb.Out("string"),
    "messages": lb.Out("list", items=MESSAGE),
    "more": lb.Out("int"),
    "earlier": lb.Out("table", nullable=True, items={
        "day": lb.Out("string"),
        "count": lb.Out("int"),
        "first_at": lb.Out("float"),
        "before": lb.Out("string"),
    }),
}

#: `/api/mail-state`, read from the books and the record's last `ASK_TTL` (a day).
#: `queued`: each address with a row in the books, by qualified name: how many rows wait,
#: how many are in its session (`handed` or `in_digest`), and the authors of the waiting
#: ones, oldest message first, each once, `is_operator` true for the operator (`operator`
#: or a name the directory gives the operator). `owed`: the verified `[reply-once]` asks
#: to the operator that no later message from the operator answers, oldest first, each
#: with `kept_by`, the module that keeps its questions (`kept_asks`), or null while comms
#: alone counts it. The body fields are the same as in `MESSAGE`. `asks`: open asks
#: between agents, the newest per pair, followed by
#: the open asks to the operator, oldest first. `read` is false while the books hold the
#: awaited name's row for it, else null. `last`: each address's newest message, by it or
#: to it. `operator_names`: the names that are the operator, `operator` and each name the
#: directory gives the operator, in name order; the page makes no agent row of them. `state` and
#: `detail` are as `MESSAGES`'; an error answers empty lists and `operator_names` as
#: `["operator"]`.
MAIL_STATE = {
    "state": lb.Out("string"),
    "detail": lb.Out("string", nullable=True),
    "today": lb.Out("string"),
    "queued": lb.Out("list", items=lb.Out("table", items={
        "qualified": lb.Out("string"),
        "waiting": lb.Out("int"),
        "handed": lb.Out("int"),
        "from": lb.Out("list", items=lb.Out("table", items={
            "qualified": lb.Out("string"),
            "is_operator": lb.Out("bool"),
        })),
    })),
    "owed": lb.Out("list", items=lb.Out("table", items={
        "message_id": lb.Out("string"),
        "author": lb.Out("string"),
        "at": lb.Out("float"),
        **_MESSAGE_BODY,
        "kept_by": lb.Out("string", nullable=True),
    })),
    "asks": lb.Out("list", items=lb.Out("table", items={
        "asker": lb.Out("string"),
        "awaited": lb.Out("string"),
        "message_id": lb.Out("string"),
        "at": lb.Out("float"),
        "read": lb.Out("bool", nullable=True),
    })),
    "last": lb.Out("list", items=lb.Out("table", items={
        "qualified": lb.Out("string"),
        "at": lb.Out("float"),
    })),
    "operator_names": lb.Out("list", items=lb.Out("string")),
}

#: `/api/queue?name=`: the messages the address `name` has a row for in the books'
#: `queue` (waiting, or in its session), oldest first, at most fifty, each with that
#: address's row first in `rows`; `more`, how many rows are past the last one sent.
#: `state` and `detail` are as `MESSAGES`'; an error answers no message.
QUEUE = {
    "state": lb.Out("string"),
    "detail": lb.Out("string", nullable=True),
    "messages": lb.Out("list", items=MESSAGE),
    "more": lb.Out("int"),
}

#: `/api/thread?a=&b=&before=&after=&oldest=&limit=`: the messages between the
#: addresses `a` and `b` (by one, with a tag naming the other), or by or to `a` without
#: `b`, oldest first. Without `after`: the newest `limit` below `before` (or the newest of
#: all), and `earlier`, the pair's messages before the oldest sent, how many and the
#: oldest one's time, or null when there are none; `changed` is null. With `after` (the
#: newest message id the page holds) and `oldest` (the oldest it holds), a refresh: every
#: message of the pair above `after`, `earlier` null, and `changed`, the read state of
#: every recipient the view shows, for the messages from `oldest` to `after` (from the
#: first when `oldest` is absent): between `a` and `b`, each with a row in the books for
#: either, with those rows, so a message the page holds that `changed` doesn't list has
#: no row for either; without `b`, each of `a`'s with a row for any name, with all its
#: rows, so a message not listed has none. `oldest` without `after`, or above it, is
#: refused. `count_today` is the pair's messages today, `today` the page server's local
#: date. `state` and `detail` are as `MESSAGES`'; an error answers no message.
THREAD = {
    "state": lb.Out("string"),
    "detail": lb.Out("string", nullable=True),
    "today": lb.Out("string"),
    "messages": lb.Out("list", items=MESSAGE),
    "count_today": lb.Out("int"),
    "earlier": lb.Out("table", nullable=True, items={
        "count": lb.Out("int"),
        "first_at": lb.Out("float"),
    }),
    "changed": lb.Out("list", nullable=True, items=lb.Out("table", items={
        "message_id": lb.Out("string"),
        "rows": lb.Out("list", items=DELIVERY),
    })),
}

#: `/api/name-of?session=`: the names comms bound to the session id `session`, one per
#: span, newest first (`spans.py`): a span runs from the bind, or the moment the binding's
#: session id became this one, to the release or the next change. `qualified` is the bound
#: name; `from` and `until` are epoch seconds, `until` null while the span is open. A
#: session comms never bound, or whose spans it no longer keeps, has none. Nothing here
#: carries a mark: names, times and nothing else. `state` and `detail` are as
#: `MESSAGES`'; an error answers no span.
NAME_OF = {
    "state": lb.Out("string"),
    "detail": lb.Out("string", nullable=True),
    "spans": lb.Out("list", items=lb.Out("table", items={
        "qualified": lb.Out("string"),
        "from": lb.Out("float"),
        "until": lb.Out("float", nullable=True),
    })),
}

#: `/api/senders?name=&since=&until=`: the messages to the address `name` from `since`
#: to `until` (whole epoch seconds, both ends kept; without `until`, to now), by author:
#: `qualified`, the author as `MESSAGE`'s `author` names it; `count`, its messages naming
#: `name`; `at`, the newest one's time, epoch seconds; most first, then the newest first.
#: `sent` is how many messages `name` wrote in that time. Withdrawn messages are not
#: counted. Nothing here carries a mark: names, counts and times. `state` and `detail`
#: are as `MESSAGES`'; an error answers no sender and `sent` 0.
SENDERS = {
    "state": lb.Out("string"),
    "detail": lb.Out("string", nullable=True),
    "senders": lb.Out("list", items=lb.Out("table", items={
        "qualified": lb.Out("string"),
        "count": lb.Out("int"),
        "at": lb.Out("float"),
    })),
    "sent": lb.Out("int"),
}

#: One unresolved expiry obligation. The row is the same durable record
#: `moxi comms notices --json` prints; `state` is pending, queued, delivered or refused.
NOTICE = lb.Out("table", items={
    "message_id": lb.Out("string"),
    "expired_recipient": lb.Out("string"),
    "source_author": lb.Out("string", nullable=True),
    "source_sent_at": lb.Out("string", nullable=True),
    "expired_at": lb.Out("string"),
    "state": lb.Out("string"),
    "owner": lb.Out("string", nullable=True),
    "attempted_at": lb.Out("string", nullable=True),
    "delivery": lb.Out("string", nullable=True),
    "reason": lb.Out("string", nullable=True),
    "resolved_at": lb.Out("string", nullable=True),
    "resolved_by": lb.Out("string", nullable=True),
})

NOTICES = {
    "state": lb.Out("string"),
    "detail": lb.Out("string", nullable=True),
    "notices": lb.Out("list", items=NOTICE),
}

#: The body of `/api/check` and `/api/send`: `to` one address, `text` the message
#: without its address line, at most the record's cap in characters, `posture` the reply
#: it wants, `held` to hold it for the recipient's next turn, `reply_to` the id (a
#: string of digits) of the message it answers, and `steer`, not required and false when
#: left out, to ask for it to go into the recipient's running turn (`--steer`; refused
#: beside `held`, as the verb refuses it).
SEND_BODY = {
    "to": lb.Field("string", max=200),
    "text": lb.Field("string", max=MAX_CONTENT_LENGTH),
    "posture": lb.Field("enum", values=POSTURES),
    "held": lb.Field("bool"),
    "reply_to": lb.Field("string", required=False, max=19),
    "steer": lb.Field("bool", required=False),
}
#: The acts' body cap in bytes: 16,000 characters can be 64,000 bytes of UTF-8, and
#: 96,000 once JSON escapes them.
SEND_BODY_CAP_BYTES = 128 * 1024

#: What `/api/check` and `/api/send` answer: the verb's `outcome` (`would-send`, `sent`,
#: `refused`, `cache-unread`, `blocked`, `offline`, `failed` or `unknown`); the posted
#: message's id, a string of digits, or null; each recipient's `delivery` (`live`,
#: `unchecked`, `held-cold`, `held-flag`, `waiting`, `unbound` or `operator`), with
#: `cold_at`, line zero's time its cache goes or went cold in epoch seconds, or null, and
#: `steers` (`api.Recipient.steers`) on a body with `steer` true: true where the daemon
#: said the message may go into the recipient's running turn and it is delivered now,
#: false where it said it can't, null where comms can't say and on every other body;
#: `refusal`, the code of why nothing was posted, or null; and `reply_notes`, the lines
#: the module that keeps questions answered about a posted reply
#: (`api.SendResult.reply_notes`), empty on every other answer made from the verb's
#: result and left out of a refusal the page server gives itself (`pageacts.refused`).
#: No answer carries any other text of the verb's.
SENT = {
    "outcome": lb.Out("string"),
    "message_id": lb.Out("string", nullable=True),
    "recipients": lb.Out("list", items=lb.Out("table", items={
        "qualified": lb.Out("string"),
        "delivery": lb.Out("string"),
        "cold_at": lb.Out("float", nullable=True),
        "steers": lb.Out("bool", nullable=True),
    })),
    "refusal": lb.Out("table", nullable=True, items={"code": lb.Out("string")}),
    "reply_notes": lb.Out("list", items=lb.Out("string")),
}

#: What `/api/take-back` answers: the verb's `outcome` (`deleted`, `refused`, `offline`,
#: `unknown` or `failed`); the qualified names it was `withdrawn` from, those that had it
#: already (`delivered`) and those whose copy had `expired`; and `refusal`, the code of
#: why nothing was withdrawn, or null. No answer carries the verb's text.
TAKEN = {
    "outcome": lb.Out("string"),
    "withdrawn": lb.Out("list", items=lb.Out("string")),
    "delivered": lb.Out("list", items=lb.Out("string")),
    "expired": lb.Out("list", items=lb.Out("string")),
    "refusal": lb.Out("table", nullable=True, items={"code": lb.Out("string")}),
}

PAGE = lb.Page(
    routes=(
        lb.Route("/api/roster", "read", "moxi_comms.pagehandlers:roster",
                 returns={"now": lb.Out("float"), "today": lb.Out("string"), **ROSTER}),
        lb.Route("/api/mail", "read", "moxi_comms.pagehandlers:mail", returns=MAIL,
                 gateway=True),
        lb.Route("/api/events", "read", "moxi_comms.pagehandlers:events", stream=True,
                 topics={"roster": lb.Out("table", items={
                     **ROSTER, "last_message_id": lb.Out("string"),
                 })}),
        lb.Route("/api/messages", "read", "moxi_comms.pagereads:messages",
                 query={"day": lb.Field("string", required=False, max=10),
                        "before": lb.Field("string", required=False, max=19),
                        "limit": lb.Field("int", required=False, max=500)},
                 returns=MESSAGES),
        lb.Route("/api/mail-state", "read", "moxi_comms.pagereads:mail_state",
                 returns=MAIL_STATE),
        lb.Route("/api/queue", "read", "moxi_comms.pagereads:queue",
                 query={"name": lb.Field("string", max=200)},
                 returns=QUEUE),
        lb.Route("/api/thread", "read", "moxi_comms.pagereads:thread",
                 query={"a": lb.Field("string", max=200),
                        "b": lb.Field("string", required=False, max=200),
                        "before": lb.Field("string", required=False, max=19),
                        "after": lb.Field("string", required=False, max=19),
                        "oldest": lb.Field("string", required=False, max=19),
                        "limit": lb.Field("int", required=False, max=100)},
                 returns=THREAD),
        lb.Route("/api/name-of", "read", "moxi_comms.pagereads:name_of",
                 query={"session": lb.Field("string", max=200)},
                 returns=NAME_OF),
        lb.Route("/api/senders", "read", "moxi_comms.pagereads:senders",
                 query={"name": lb.Field("string", max=200),
                        "since": lb.Field("int"),
                        "until": lb.Field("int", required=False)},
                 returns=SENDERS),
        lb.Route("/api/notices", "read", "moxi_comms.pagereads:notices",
                 returns=NOTICES),
        lb.Route("/api/check", "act", "moxi_comms.pageacts:check", body=SEND_BODY,
                 body_cap=SEND_BODY_CAP_BYTES, returns=SENT),
        lb.Route("/api/send", "act", "moxi_comms.pageacts:send", body=SEND_BODY,
                 body_cap=SEND_BODY_CAP_BYTES, returns=SENT),
        lb.Route("/api/take-back", "act", "moxi_comms.pageacts:take_back",
                 body={"message_id": lb.Field("string", max=19)}, returns=TAKEN),
    ),
    assets="web",
)

__all__ = ["DELIVERY", "MAIL", "MAIL_STATE", "MESSAGE", "MESSAGES", "NAME_OF", "NOTICE", "NOTICES", "PAGE", "QUEUE",
           "ROSTER",
           "ROW", "SEND_BODY", "SEND_BODY_CAP_BYTES", "SENDERS", "SENT", "TAKEN", "THREAD"]
