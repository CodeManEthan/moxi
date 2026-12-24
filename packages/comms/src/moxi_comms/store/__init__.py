"""comms.db: comms' one store, `STATE/comms/comms.db`.

It holds the record (rooms, messages), the delivery books (queue, digests, cursors,
dropped, expiry_notices), the binding history (bindings), the directory (identities, operators), the
send-only names (reserved: the names modules reserve and the names programs register),
the hashes of comms' per-session tool tokens (mcp_tokens), the session ids each binding
served (spans), the granted senders (`grants`, and `grant_posts`, the invocation id of
a message posted under a grant), the messages under a send-only name that take replies
(`reply_marks`), the messages whose questions the module that keeps questions holds
(`kept_asks`), and `meta`. `schema.py` has the tables.

Who writes what:

  * the daemon writes `messages`, `queue`, `digests`, `cursors`, `bindings`, `dropped`,
    expiry-notice attempts, `mcp_tokens`, `spans`, `reply_marks` and `meta.next_id`; `moxi comms notices`
    writes only an expiry notice's explicit resolution;
  * provisioning writes `identities`, `operators` and `rooms`;
  * the reserved-names listener and the `send-only` verbs write `reserved`, with the
    `bindings` row of kind `reserved` that goes with each send-only name;
  * `grant_sender`, `claim` and `revoke_grant` write `grants`, and so does the
    reconcile of send-only names when it revokes a grant whose claim has ended; the
    daemon writes `grant_posts` with the message a granted sender posts;
  * the process that posted a send writes `kept_asks`, once the module that keeps
    questions answered that it recorded some of them (`kept_asks.py`);
  * the move of comms 0.2's files writes every table, once.

Every writer opens the store through `open_write` and writes through
`moxi.store.transaction`; nothing else in comms opens it for writing. A reader that must
not write uses `open_read`.
"""

from __future__ import annotations

from .open import (
    ABSENT,
    MARKED,
    MIGRATE_LOCK,
    UNMARKED,
    StepMismatch,
    StoreRefused,
    Unmoved,
    open_read,
    open_write,
    path,
    state_of,
    zero_two_files,
)
from .schema import ID_BASE, META_MIGRATED_FROM, META_NEXT_ID, STEPS, TABLES

__all__ = ["ABSENT", "MARKED", "MIGRATE_LOCK", "UNMARKED", "StepMismatch", "StoreRefused",
           "Unmoved", "open_read", "open_write", "path", "state_of", "zero_two_files",
           "ID_BASE", "META_MIGRATED_FROM", "META_NEXT_ID", "STEPS", "TABLES"]
