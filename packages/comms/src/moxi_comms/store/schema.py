"""comms.db's schema: the steps `moxi.store.migrate` walks, one per `user_version`.

Version 1 is the whole store, version 2 renames the operator's `author_kind`, version 3
adds `mcp_tokens`, the hashes of the per-session tokens comms' tools take, version 4
adds `reserved.holder`, which says who holds a send-only name, version 5 adds
`scoped`, the words modules declare for scoped senders, version 6 adds `spans`, the
session ids each binding served and when, version 7 adds `grants` and `grant_posts`,
version 8 adds durable expiry notices, version 9 marks a granted post as a report or
finding, version 10 adds `hands`, each time a message was sent into a terminal that
takes texts itself, version 11 adds `messages.person`, the person mark a message on the
operator's lane carries, and version 12 adds `reply_marks`, the messages under a send-only
name that take replies until a time. Each table names what it holds; the rules
about who writes which table live in
`store/__init__.py`.

Times are the record's own spelling, `%Y-%m-%dT%H:%M:%SZ` in UTC, which sorts as it
reads, so a containment test is a string comparison. The one exception is
`messages.expires_at`, a whole Unix second, the same number line zero's `[expires:...]`
token carries, so the store compares it with the clock without parsing.

Ids are integers from `ID_BASE` that only grow, drawn from `meta.next_id`. Rooms,
principals and messages share the counter.
"""

from __future__ import annotations

#: The counter's floor. Larger than every id an older record issued (ids of that era
#: stay below it until 2049), and well inside `INTEGER PRIMARY KEY`'s signed 64 bits, so
#: no id issued here sorts before an older one.
ID_BASE = 2 ** 62

#: `meta` keys.
META_NEXT_ID = "next_id"
#: Set by the move of comms 0.2's files: "0.2", with the time and the moved files'
#: fingerprint beside it. A store that has it is never moved into again.
META_MIGRATED_FROM = "migrated_from"
#: The conversion markers comms 0.2 kept in its record. The move of 0.2's files carries
#: them; on a fresh store the daemon's first start finds nothing older and sets them.
META_AUTHOR_STAMPS = "author_stamps"
META_QUEUE_MIGRATED = "queue_migrated"

#: The values a column may take, where the schema checks them.
QUEUE_STATES = ("waiting", "handed", "in_digest")
BINDING_KINDS = ("session", "reserved")
IDENTITY_KINDS = ("agent",)
IDENTITY_STATUSES = ("active", "retired")
RESERVED_STATES = ("active", "conflict", "unowned")
#: Who holds a `reserved` row's name: a module that declared it, or a program that
#: registered it (`moxi comms send-only add`). An `unowned` row has none.
RESERVED_HOLDERS = ("module", "program")
DROP_REASONS = ("expired", "withdrawn", "reserved")
ROOM_KINDS = ("names",)
#: The states of a `scoped` row's word: declared by one module, or by more than one.
SCOPED_STATES = ("active", "conflict")
#: Why a per-session tool token was revoked (`mcp/tokens.py`).
REVOKED_WHY = ("session-ended", "name-lost", "superseded", "port-taken", "uninstall")
#: What the queue owner's attempt for one expired recipient came to.
EXPIRY_NOTICE_STATES = ("pending", "queued", "delivered", "refused")
#: What a granted post carries to turns.
GRANT_POST_KINDS = ("report", "finding")
#: How a hand ended: seen in its terminal, put back after the tool refused it or never
#: had it, put back by a choice to send it again, or let go by a choice.
HAND_ENDS = ("seen", "refused", "never-had-it", "sent-again", "let-go")


def _among(column: str, values) -> str:
    return f"CHECK ({column} IN ({', '.join(repr(v) for v in values)}))"


V1 = f"""
CREATE TABLE meta (
    key          TEXT PRIMARY KEY,
    value        TEXT NOT NULL
);
INSERT INTO meta(key, value) VALUES ('{META_NEXT_ID}', '{ID_BASE}');

-- The record's channels and the directory's rooms, one row per room. A room the record
-- made has no kind until provisioning names it.
CREATE TABLE rooms (
    room_id      TEXT PRIMARY KEY,
    name         TEXT NOT NULL UNIQUE,
    kind         TEXT {_among("kind", ROOM_KINDS).replace("CHECK (", "CHECK (kind IS NULL OR ")},
    created_at   TEXT NOT NULL
);

CREATE TABLE messages (
    id             INTEGER PRIMARY KEY,
    room_id        TEXT NOT NULL,
    author_id      TEXT NOT NULL,
    author_kind    TEXT NOT NULL,      -- identity, operator, or reserved (a module's name)
    author_display TEXT NOT NULL,
    content        TEXT NOT NULL,
    timestamp      TEXT NOT NULL,
    interrupt      INTEGER NOT NULL DEFAULT 0 CHECK (interrupt IN (0, 1)),
    expires_at     INTEGER,            -- Unix second; NULL: the message never expires
    withdrawn_at   TEXT                -- NULL: not withdrawn
);
CREATE INDEX messages_room ON messages(room_id, id);
CREATE INDEX messages_expiry ON messages(expires_at) WHERE expires_at IS NOT NULL;

-- One row per (recipient name, message) until the message is acked or dropped.
CREATE TABLE queue (
    name           TEXT NOT NULL,
    message_id     INTEGER NOT NULL,
    queued_at      TEXT NOT NULL,
    held           INTEGER NOT NULL DEFAULT 0 CHECK (held IN (0, 1)),
    state          TEXT NOT NULL DEFAULT 'waiting' {_among("state", QUEUE_STATES)},
    binding_id     INTEGER,            -- the binding a handed row went to
    digest_id      INTEGER,            -- the digest an in_digest row is in
    digested_once  INTEGER NOT NULL DEFAULT 0 CHECK (digested_once IN (0, 1)),
    PRIMARY KEY (name, message_id)
);
CREATE INDEX queue_message ON queue(message_id);
CREATE INDEX queue_digest ON queue(digest_id) WHERE digest_id IS NOT NULL;

-- One row per digest an adapter opened: the ids it kept, its text, and how its turn went.
CREATE TABLE digests (
    id             INTEGER PRIMARY KEY,
    name           TEXT NOT NULL,
    binding_id     INTEGER,
    opened_at      TEXT NOT NULL,
    ids            TEXT NOT NULL,      -- a JSON list of message ids
    text           TEXT NOT NULL,
    started_at     TEXT,
    ended_at       TEXT,
    outcome        TEXT
);
CREATE INDEX digests_open ON digests(name) WHERE ended_at IS NULL;

-- Each name's delivery cursor: the highest id acked, clamped below its lowest live row.
CREATE TABLE cursors (
    name           TEXT PRIMARY KEY,
    message_id     INTEGER NOT NULL,
    updated_at     TEXT NOT NULL
);

-- The binding history: who held a name, when. A row is history, never a live binding.
CREATE TABLE bindings (
    id             INTEGER PRIMARY KEY,
    qualified      TEXT NOT NULL,      -- the match-gate compares this to the display
    name           TEXT NOT NULL,
    scope          TEXT NOT NULL,
    tier           TEXT NOT NULL,      -- the tier a verified match reports
    adapter        TEXT NOT NULL,
    bound_at       TEXT NOT NULL,
    released_at    TEXT,               -- NULL while the binding is live
    fenced         INTEGER NOT NULL DEFAULT 0 CHECK (fenced IN (0, 1)),
    kind           TEXT NOT NULL DEFAULT 'session' {_among("kind", BINDING_KINDS)}
);
CREATE INDEX bindings_identity ON bindings(name, scope);
CREATE INDEX bindings_open ON bindings(id) WHERE released_at IS NULL;

-- Standing identities, and retired ones.
CREATE TABLE identities (
    name           TEXT NOT NULL,
    scope          TEXT NOT NULL DEFAULT 'global',
    status         TEXT NOT NULL DEFAULT 'active' {_among("status", IDENTITY_STATUSES)},
    kind           TEXT NOT NULL DEFAULT 'agent' {_among("kind", IDENTITY_KINDS)},
    created_at     TEXT NOT NULL,
    PRIMARY KEY (name, scope)
);

CREATE TABLE operators (
    user_id        TEXT PRIMARY KEY,
    name           TEXT NOT NULL,
    created_at     TEXT NOT NULL,
    token_hash     TEXT
);

-- Send-only names a module declared, and the names that couldn't be reserved. Version 4
-- adds `holder`.
CREATE TABLE reserved (
    name           TEXT PRIMARY KEY,
    module         TEXT,               -- NULL for an unowned row
    token_hash     TEXT,
    state          TEXT NOT NULL {_among("state", RESERVED_STATES)},
    reserved_at    TEXT,
    freed_at       TEXT,
    note           TEXT
);

-- What left a name's queue without being delivered, and why.
CREATE TABLE dropped (
    message_id     INTEGER NOT NULL,
    name           TEXT NOT NULL,
    reason         TEXT NOT NULL {_among("reason", DROP_REASONS)},
    at             TEXT NOT NULL,
    PRIMARY KEY (message_id, name)
);

CREATE TABLE principals (
    principal_id   TEXT PRIMARY KEY,
    name           TEXT NOT NULL UNIQUE
);
CREATE TABLE denied (
    principal_id   TEXT NOT NULL,
    channel_id     TEXT NOT NULL,
    PRIMARY KEY (principal_id, channel_id)
);
"""

#: Version 2: the operator's messages say `operator`, the name the rest of comms gives the
#: operator, where version 1 wrote `user`. Nothing else changes.
V2 = """
UPDATE messages SET author_kind = 'operator' WHERE author_kind = 'user';
"""

#: Version 3: the per-session tokens of comms' tools, one row per token, keyed by the
#: token's SHA-256 hex. The token itself is never stored. `claim_key` is the claim of the
#: adapter that registered it, `identity` the qualified name that claim binds, and
#: `binding_id` the `bindings` row of its live binding, NULL between bindings. A row is
#: never deleted: a revoked one keeps `revoked_at` and `revoked_why`, so its token is
#: refused for good. Only the daemon writes it.
V3 = f"""
CREATE TABLE mcp_tokens (
    token_hash     TEXT PRIMARY KEY,
    claim_key      TEXT NOT NULL,
    identity       TEXT NOT NULL,
    adapter        TEXT NOT NULL,
    binding_id     INTEGER,
    created_at     TEXT NOT NULL,
    revoked_at     TEXT,
    revoked_why    TEXT {_among("revoked_why", REVOKED_WHY).replace(
        "CHECK (", "CHECK (revoked_why IS NULL OR ")},
    CHECK ((revoked_at IS NULL) = (revoked_why IS NULL))
);
CREATE INDEX mcp_tokens_claim ON mcp_tokens(claim_key) WHERE revoked_at IS NULL;
CREATE INDEX mcp_tokens_binding ON mcp_tokens(binding_id) WHERE binding_id IS NOT NULL;
"""

#: Version 4: `reserved.holder`, who holds a send-only name: `module` for a row a module's
#: declaration wrote, `program` for a name a program registered, NULL for an `unowned`
#: row an older comms kept. Every row older than this step that isn't unowned is a
#: module's. A program-held row has no `module`.
V4 = f"""
ALTER TABLE reserved ADD COLUMN holder TEXT
    {_among("holder", RESERVED_HOLDERS).replace("CHECK (", "CHECK (holder IS NULL OR ")};
UPDATE reserved SET holder = 'module' WHERE state != 'unowned';
"""

#: Version 5: `scoped`, one row per word a module declares for scoped senders
#: (`scoped.py`). `module` is the word's owner while it is `active`, NULL in `conflict`;
#: `declared_by` names every module that declares it, space-separated; `token_hash` is
#: the hash of the owner's token for the word; `declared_at` is when it last became
#: declared, and a row with `freed_at` set is declared by nobody now.
V5 = f"""
CREATE TABLE scoped (
    word           TEXT PRIMARY KEY,
    module         TEXT,
    declared_by    TEXT NOT NULL,
    description    TEXT,
    token_hash     TEXT,
    state          TEXT NOT NULL {_among("state", SCOPED_STATES)},
    declared_at    TEXT,
    freed_at       TEXT,
    note           TEXT
);
"""

#: Version 6: `spans`, one row per stretch of time a binding served one session id
#: (`spans.py`): `qualified` the bound name, `binding_id` its `bindings` row (NULL when
#: that went unrecorded), `from_at` when the session id was bound or became the binding's,
#: `until_at` when the binding was released or its session id changed, NULL while open.
#: The table is kept apart from `bindings`, within fixed bounds of its own.
V6 = """
CREATE TABLE spans (
    id             INTEGER PRIMARY KEY,
    session_id     TEXT NOT NULL,
    qualified      TEXT NOT NULL,
    binding_id     INTEGER,
    from_at        TEXT NOT NULL,
    until_at       TEXT
);
CREATE INDEX spans_session ON spans(session_id);
CREATE INDEX spans_open ON spans(id) WHERE until_at IS NULL;
CREATE INDEX spans_ended ON spans(until_at) WHERE until_at IS NOT NULL;
"""

#: Version 7: `grants`, one row per granted sender (`grants.py`). `name` is formed as a
#: scoped sender's name is; `recipient` is who it sends to; `launch` is the launch the
#: grant belongs to; `unclaimed_s` is how long, in seconds, it may stay unclaimed.
#: `credential_hash` is the hash of the credential the first claim hands out, NULL until
#: then. A row with `revoked` 0 holds `name`; the partial unique index frees it once the
#: grant is revoked. `grant_posts` keeps the invocation id of a message posted under a
#: grant, apart from the message text.
V7 = """
CREATE TABLE grants (
    id               TEXT PRIMARY KEY,
    name             TEXT NOT NULL,
    recipient        TEXT NOT NULL,
    word             TEXT NOT NULL,
    launch           TEXT NOT NULL,
    claimed          INTEGER NOT NULL DEFAULT 0 CHECK (claimed IN (0, 1)),
    revoked          INTEGER NOT NULL DEFAULT 0 CHECK (revoked IN (0, 1)),
    credential_hash  TEXT,
    claim_pid        INTEGER,
    claim_started    TEXT,
    granted_at       TEXT NOT NULL,
    claimed_at       TEXT,
    revoked_at       TEXT,
    unclaimed_s      REAL NOT NULL CHECK (unclaimed_s >= 0),
    CHECK ((claimed = 0) = (credential_hash IS NULL)),
    CHECK ((claimed = 0) = (claimed_at IS NULL)),
    CHECK ((revoked = 0) = (revoked_at IS NULL))
);
CREATE UNIQUE INDEX grants_name ON grants(name) WHERE revoked = 0;

CREATE TABLE grant_posts (
    message_id       INTEGER PRIMARY KEY,
    grant_id         TEXT NOT NULL,
    invocation       TEXT NOT NULL
);
"""

#: Version 8: one owner obligation per expired recipient. Existing expired drops become
#: pending obligations at upgrade; the same anti-join recovers any late old-format row.
#: Resolution marks a row and never deletes it.
V8 = f"""
CREATE TABLE expiry_notices (
    message_id          INTEGER NOT NULL,
    expired_recipient   TEXT NOT NULL,
    source_author       TEXT,
    source_sent_at      TEXT,
    expired_at          TEXT NOT NULL,
    state               TEXT NOT NULL DEFAULT 'pending' {_among("state", EXPIRY_NOTICE_STATES)},
    owner               TEXT,
    attempted_at        TEXT,
    delivery            TEXT,
    reason              TEXT,
    resolved_at         TEXT,
    resolved_by         TEXT,
    PRIMARY KEY (message_id, expired_recipient)
);
CREATE INDEX expiry_notices_open ON expiry_notices(expired_at)
    WHERE resolved_at IS NULL;
INSERT OR IGNORE INTO expiry_notices(
    message_id, expired_recipient, source_author, source_sent_at, expired_at
)
SELECT d.message_id, d.name, m.author_display, m.timestamp, d.at
FROM dropped d LEFT JOIN messages m ON m.id = d.message_id
WHERE d.reason = 'expired';
"""

#: Version 9: whether a granted post is the child's final report or a streamed finding.
#: Older rows are final reports.
V9 = f"""
ALTER TABLE grant_posts ADD COLUMN kind TEXT NOT NULL DEFAULT 'report'
    {_among("kind", GRANT_POST_KINDS)};
"""

#: Version 10: `hands`, one row per time a message was sent into the terminal of a
#: session that takes texts itself (`unseen.py`): `id` is the hand's number, `name` the
#: recipient, `launch` the claim key its adapter bound with, `adapter` that binding's
#: kind, `binding_id` its `bindings` row, `queued_at` the message's first queue time,
#: `sent_at` when it was given to the terminal, `told_at` when the notice that it hasn't
#: shown went or ended for good, and `told_to` whom it went to (space-separated, empty
#: when it reached nobody). While `ended_at` is NULL the message has no `queue` row
#: for the name; `ended` says how it ended (`HAND_ENDS`) and `ended_by` who ended it.
#: The reason the tool gave for refusing it has a column of its own, and `withdrawn_at`
#: is a withdrawal its author made while it was open. The two partial unique indexes keep one open hand
#: per message and recipient, and one per recipient and launch.
V10 = f"""
CREATE TABLE hands (
    id             INTEGER PRIMARY KEY,
    message_id     INTEGER NOT NULL,
    name           TEXT NOT NULL,
    launch         TEXT NOT NULL,
    adapter        TEXT NOT NULL,
    binding_id     INTEGER,
    queued_at      TEXT NOT NULL,
    sent_at        TEXT NOT NULL,
    told_at        TEXT,
    told_to        TEXT,
    ended_at       TEXT,
    ended          TEXT {_among("ended", HAND_ENDS).replace(
        "CHECK (", "CHECK (ended IS NULL OR ")},
    ended_by       TEXT,
    refused        TEXT,
    withdrawn_at   TEXT,
    CHECK ((ended_at IS NULL) = (ended IS NULL))
);
CREATE INDEX hands_message ON hands(message_id, name);
CREATE UNIQUE INDEX hands_open_message ON hands(message_id, name) WHERE ended_at IS NULL;
CREATE UNIQUE INDEX hands_open_launch ON hands(name, launch) WHERE ended_at IS NULL;
"""

#: Version 11: `messages.person`, 1 when the operator's lane sent the message and its
#: sender said the person test held there (the terminal's `send` and `reply`, or a page
#: signed in by the person). Older rows, and every other message, keep 0.
V11 = """
ALTER TABLE messages ADD COLUMN person INTEGER NOT NULL DEFAULT 0 CHECK (person IN (0, 1));
"""

#: Version 12: `reply_marks`, one row per message a send-only name sent marked as taking
#: replies (`reply_marks.py`): `name` is the name it was sent under, `interval_id` the
#: `bindings` row of kind `reserved` that held the name then, `recipients` the qualified
#: names it was sent to (a JSON list), `until_at` when the mark runs out, `ended_at` when
#: its sender took it off first (NULL while it didn't), and `marked_at` when it was made.
V12 = """
CREATE TABLE reply_marks (
    message_id     INTEGER PRIMARY KEY,
    name           TEXT NOT NULL,
    interval_id    INTEGER NOT NULL,
    recipients     TEXT NOT NULL,
    until_at       TEXT NOT NULL,
    ended_at       TEXT,
    marked_at      TEXT NOT NULL
);
"""

#: Version 13: `kept_asks`, one row per message whose questions the module that keeps
#: questions (`asks.py`) answered as recorded or marked as put after the post
#: (`kept_asks.py`): `kept_by` is that module's name, `kept_at` when comms was told. comms
#: counts an ask to the operator only while its message has no row here. Older messages
#: have none.
V13 = """
CREATE TABLE kept_asks (
    message_id     INTEGER PRIMARY KEY,
    kept_by        TEXT NOT NULL,
    kept_at        TEXT NOT NULL
);
CREATE INDEX kept_asks_at ON kept_asks(kept_at);
"""

#: The steps, oldest first; the store's `user_version` counts those run.
STEPS = (V1, V2, V3, V4, V5, V6, V7, V8, V9, V10, V11, V12, V13)

#: The tables the steps make, in the order above.
TABLES = ("meta", "rooms", "messages", "queue", "digests", "cursors", "bindings",
          "identities", "operators", "reserved", "dropped", "principals", "denied",
          "mcp_tokens", "scoped", "spans", "grants", "grant_posts", "expiry_notices",
          "hands", "reply_marks", "kept_asks")

__all__ = [
    # keep-sorted start
    "BINDING_KINDS",
    "DROP_REASONS",
    "EXPIRY_NOTICE_STATES",
    "GRANT_POST_KINDS",
    "HAND_ENDS",
    "IDENTITY_KINDS",
    "IDENTITY_STATUSES",
    "ID_BASE",
    "META_AUTHOR_STAMPS",
    "META_MIGRATED_FROM",
    "META_NEXT_ID",
    "META_QUEUE_MIGRATED",
    "QUEUE_STATES",
    "RESERVED_HOLDERS",
    "RESERVED_STATES",
    "REVOKED_WHY",
    "ROOM_KINDS",
    "SCOPED_STATES",
    "STEPS",
    "TABLES",
    "V1",
    "V10",
    "V11",
    "V12",
    "V13",
    "V2",
    "V3",
    "V4",
    "V5",
    "V6",
    "V7",
    "V8",
    "V9",
    # keep-sorted end
]
