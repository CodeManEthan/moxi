"""Whose words line counts as the operator's own words (`words.py`).

What a words line is worth depends on who sent the message: one of the connector's names
(`[connector] identity` and `identities`) or a name in `[words] from`, verified and bound
as a standing identity when it sent it, or the operator. `api.operator_words` answers that
for a message id. A session's adapter asks the same test of a message it holds
(`from_connector`), before it lets one into a running turn, and a send that asks to steer
asks it of its own words before it posts (`connector_words_count`).
"""

from __future__ import annotations

import logging
import sqlite3

from moxi.config import ConfigError

from . import attribution as attribution_mod
from . import config, directory, paths
from . import words as words_mod
from .attribution import (TIER_CHOSEN, TIER_EPHEMERAL, TIER_OPERATOR, TIER_STANDING,
                          TIER_UNKNOWN, VERIFIED)
from .client import DaemonError
from .store.open import StoreRefused

log = logging.getLogger("comms.words")

#: The tiers a session binds at: what the name was when it sent is read for these.
SESSION_TIERS = frozenset({
    TIER_CHOSEN,
    TIER_EPHEMERAL,
    TIER_STANDING,
})


def sent_tier(author: dict, at: str) -> str:
    """The tier of a message's `author` when it was sent `at`: a verified session's from
    the binding history (`tier_at`), any other as the message has it."""
    if author["attribution"] == VERIFIED and author["tier"] in SESSION_TIERS:
        return tier_at(author["name"], at)
    return author["tier"]


def tier_at(qualified: str, at: str) -> str:
    """The tier `qualified` was bound at when `at` was stamped (`attribution.tier_at`),
    `unknown` when the history holds no binding then."""
    try:
        conn = directory.connect(paths.comms_db(), read_only=True)
        try:
            tier = attribution_mod.tier_at(conn, qualified, at)
        finally:
            conn.close()
    except (sqlite3.Error, StoreRefused, OSError) as exc:
        raise DaemonError("comms' binding history can't be read, so comms can't say what "
                          f"{qualified} was when it sent the message ({exc})") from exc
    return TIER_UNKNOWN if tier is None else tier


def refusal(name: str, tier: str, attribution: str, text: str, words,
            senders: tuple) -> str | None:
    """Why the message's words don't count as the operator's, with the cure; None when
    they do. Who sent it comes before what it carries, so nobody whose words line
    wouldn't count is told to write one."""
    verified = attribution == VERIFIED
    if not (verified and tier == TIER_OPERATOR):
        if name not in senders:
            return (f"{name} sent it, and only {' or '.join(senders)} may carry the "
                    "operator's words. Point at a message of theirs.")
        if not verified:
            return f"comms can't verify that {name} sent it."
        if tier == TIER_UNKNOWN:
            return (f"comms has no record of the session that held {name} when it was "
                    f"sent, so it can't tell whether {name} was a standing identity "
                    f"then. Have {name} send it again; if that reads the same, restart "
                    "comms' daemon, relaunch that session and send it once more.")
        if tier != TIER_STANDING:
            return (f"{name} was not bound as a standing identity when it was sent "
                    f"(it was {tier}). Provision the name (moxi-comms-provision "
                    f"--standing {name}), relaunch its session and have it send the "
                    "message again.")
    if words is not None:
        return None
    if verified and tier == TIER_OPERATOR and words_mod.too_long(text):
        return (f"it doesn't end in a {words_mod.SIGIL} line: the operator's message is "
                f"longer than one carries ({words_mod.SAID_MAX} lines, "
                f"{words_mod.WORDS_MAX_CHARS} characters), so a message of this length "
                "carries none of their words. Have the operator say what they decided "
                "in a shorter message from the page's send box, or in a message file "
                "(moxi comms send --message-file).")
    if words_mod.last_line(text).startswith(words_mod.SIGIL):
        return f"its last line starts as a {words_mod.SIGIL} line but isn't a valid one."
    return f"it doesn't end in a {words_mod.SIGIL} line."


def connector_words_count(name: str, tier: str, said, senders) -> bool:
    """Whether the operator's words `said` (a parsed words line, as `words.validate`
    gives it), carried by `name` bound at `tier`, will count as theirs from one of the
    connector's names `senders`: the test `from_connector` makes of a delivered message,
    asked by a send before it posts. A name in `[words] from` is none of `senders`."""
    return (said is not None and name in senders
            and refusal(name, tier, VERIFIED, "", said, tuple(senders)) is None)


def from_connector(payload: dict) -> bool:
    """Whether a delivered `payload` carries the operator's exact words from one of the
    connector's names: the test of `api.operator_words`, less the names in
    `[words] from`, which relay words but aren't the operator's app. A config or a
    history that can't be read counts for nothing, and is logged."""
    text = payload.get("text") or ""
    words = words_mod.parse(text)
    if words is None:
        return False
    author = payload["author"]
    try:
        senders = config.load().connector.names
        if author["name"] not in senders:
            return False
        tier = sent_tier(author, payload["timestamp"])
    except (ConfigError, DaemonError) as exc:
        log.warning("comms can't tell whether message %s carries the operator's words: "
                    "%s", payload.get("message_id"), exc)
        return False
    return refusal(author["name"], tier, author["attribution"], text, words,
                   senders) is None


__all__ = [
    # keep-sorted start
    "SESSION_TIERS",
    "connector_words_count",
    "from_connector",
    "refusal",
    "sent_tier",
    "tier_at",
    # keep-sorted end
]
