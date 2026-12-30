"""The page's acts, in the page server's process: `check`, `send` and `take_back` as the
operator.

`check` and `send` run the send verb's own path (`api.check`, `api.send`) as the
operator's lane, `api.Sender.operator(<the operator's user id>)`, with the posture always given and
`new_name` set (the page offers only names the roster or the record holds), and the
box's text passed as the operator's words too (`words.quotes`): the box is the operator's
own input, so each line with something in it goes as one quote, exactly as typed, with no
`asked` (a question typed in the box is itself a quote). Text with more lines than one
words line carries, or more characters, goes as an ordinary message with no words,
never refused for it; `api.operator_words` says why such a message carries none.
A body's `steer` true is the verb's `--steer`: `check` then also asks whether each recipient
can be steered, which changes nothing else in its answer, and `send` asks for the message
to go into the recipient's running turn; beside `held` both refuse, as the verb does.
`take_back` runs `api.delete` (`moxi comms remove`) the same way. Each gives every daemon call
`ACT_TIMEOUT_S`. The verb reads the operator's credential from its chain in this process for the one
call and keeps nothing; no answer carries it. The verb closes the record it opened before
it returns, so the page server holds no writing connection past an act's answer.

**The operator's user id**: this process's `MOXI_COMMS_OPERATOR` when it is set and not blank, as
the terminal's send takes it; else the directory's one operator row, read on a
read-only connection that is closed before the act goes on. With neither (no row, two or
more, or no `comms.db`), the act refuses with the code `operator-unknown` and posts
nothing. A store that can't be read refuses with `record-unreadable`.

**The answers** carry the verb's outcome and its refusal's code, never its text: the page
words each from the outcome and the code. A blank `to` is `refused` with the code
`request-shape`, and a `message_id` or `reply_to` that is not a message id (all digits,
within SQLite's integer) is `refused` with `message-id-shape`, each before anything is
read. Any exception out of the verb is logged
once per class with its traceback but not its text, and answers the code `page-error`:
`failed` for a check, `unknown` for a send or a take-back, since one that broke may have
acted.

**The person mark**: a send reads ui's mark on the request it answers (`person()` of ui's
interface 4) and the message carries it when it is there. A page signed in without the
mark, from an agent's session among them, posts as before with no mark; a ui that can't
be loaded at interface 4, or a read that fails, gives no mark. `check` posts nothing and
reads none.

Inside an agent's session the verb refuses the operator's lane, so `check` and `send`
answer `operator-in-session`, or `operator-and-claim` when this process also carries an
agent's claim, and `take_back` answers `no-identity`.

Like `page`, this module is imported only by the page server and loopback's export.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import threading
import traceback
from collections.abc import Callable
from functools import partial
from typing import Any

from moxi import modules

from . import api, words
from .constants import OPERATOR_ENV
from .pagereads import is_message_id
from .paths import comms_db
from .sending import OUTCOME_FAILED, OUTCOME_REFUSED, OUTCOME_UNKNOWN
from .store import open_read

#: Seconds each daemon call of an act may wait, passed to the verb.
ACT_TIMEOUT_S = 10.0

#: The codes the page server answers itself, beside the verb's.
OPERATOR_UNKNOWN = "operator-unknown"
RECORD_UNREADABLE = "record-unreadable"
REQUEST_SHAPE = "request-shape"
MESSAGE_ID_SHAPE = "message-id-shape"
PAGE_ERROR = "page-error"

log = logging.getLogger("moxi.comms.page")

_logged: set[type] = set()
_logged_lock = threading.Lock()


def _log_once(err: BaseException, what: str) -> None:
    # The class and the traceback's frames, not the exception's text, which could hold
    # what the verb read.
    with _logged_lock:
        first = type(err) not in _logged
        _logged.add(type(err))
    if first:
        frames = "".join(traceback.format_tb(err.__traceback__))
        log.error("%s (%s)\n%s", what, type(err).__name__, frames)


def operator_id(env=None) -> str | None:
    """The operator's user id the acts send as: `MOXI_COMMS_OPERATOR` in `env` (this
    process's environment by default) when set and not blank, else the directory's one
    operator row; None with neither."""
    env = os.environ if env is None else env
    found = (env.get(OPERATOR_ENV) or "").strip()
    if found:
        return found
    target = comms_db()
    try:
        conn = open_read(target, check_step=True)
    except sqlite3.OperationalError:
        if not target.exists():
            return None
        raise
    try:
        rows = conn.execute("SELECT user_id FROM operators").fetchall()
    finally:
        conn.close()
    return str(rows[0][0]) if len(rows) == 1 else None


def refused(code: str, outcome: str = OUTCOME_REFUSED) -> dict[str, Any]:
    """An answer that posted nothing, with `code`: the page server's own, given without
    the verb's result, so it has no `reply_notes`."""
    return {"outcome": outcome, "message_id": None, "recipients": [],
            "refusal": {"code": code}}


def answered(result: api.SendResult) -> dict[str, Any]:
    """`result` as `page.SENT`: the outcome, the message id, each recipient's delivery and
    `steers`, the refusal's code, and what was answered about a reply (`reply_notes`).
    The verb's other text, its refusal's and each recipient's note, is left out."""
    return {
        "outcome": result.outcome,
        "message_id": None if result.message_id is None else str(result.message_id),
        "recipients": [{"qualified": r.qualified, "delivery": r.delivery,
                        "cold_at": None if r.cold_at is None else float(r.cold_at),
                        "steers": r.steers}
                       for r in result.recipients],
        "refusal": None if result.refusal is None else {"code": result.refusal.code},
        "reply_notes": [str(note) for note in result.reply_notes],
    }


def _act(call: Any, verb: Callable[..., api.SendResult], broke: str) -> dict[str, Any]:
    # One check or send as the operator. `broke` is the outcome of a failure past the
    # verb's own answers.
    body = call.body
    if not body["to"].strip():
        return refused(REQUEST_SHAPE)
    if body.get("reply_to") is not None and not is_message_id(body["reply_to"]):
        return refused(MESSAGE_ID_SHAPE)
    try:
        user = operator_id()
    except Exception as exc:
        _log_once(exc, "reading the operator's user id failed")
        return refused(RECORD_UNREADABLE, OUTCOME_FAILED)
    if user is None:
        return refused(OPERATOR_UNKNOWN)
    said = words.quotes(body["text"])
    try:
        result = verb(api.Sender.operator(user), [body["to"]], body["text"],
                      posture=body["posture"], reply_to=body.get("reply_to"),
                      held=body["held"], new_name=True, timeout_s=ACT_TIMEOUT_S,
                      words=None if said is None else list(said.said),
                      steer=body.get("steer") is True)
    except Exception as exc:
        _log_once(exc, "the page's send box failed")
        return refused(PAGE_ERROR, broke)
    return answered(result)


def check(call: Any) -> dict[str, Any]:
    """`POST /api/check`: every check `send` makes, as the operator, posting nothing:
    `would-send` with each recipient's delivery, or what a send would come to."""
    return _act(call, api.check, OUTCOME_FAILED)


def page_person() -> bool:
    """Whether the request this thread answers carries ui's person mark. Any failure,
    a ui without the mark among them, is no mark."""
    try:
        found = modules.load("ui", interface=4)
        return bool(found.ok) and found.api.person() is True
    except Exception as exc:  # noqa: BLE001 - a mark that can't be read is no mark
        _log_once(exc, "reading the page's person mark failed")
        return False


def send(call: Any) -> dict[str, Any]:
    """`POST /api/send`: the message posted as the operator, with the page's person mark
    when the request carries it: `sent` with its id and each recipient's delivery, or
    why nothing was posted."""
    return _act(call, partial(api._page_send, person=page_person()), OUTCOME_UNKNOWN)


def taken(code: str, outcome: str = OUTCOME_REFUSED) -> dict[str, Any]:
    """A take-back's answer that withdrew nothing, with `code`."""
    return {"outcome": outcome, "withdrawn": [], "delivered": [], "expired": [],
            "refusal": {"code": code}}


def take_back(call: Any) -> dict[str, Any]:
    """`POST /api/take-back`: withdraw `message_id`, which the operator sent, from every
    recipient that hasn't had it in a digest (`moxi comms remove`): `deleted` with who it
    was withdrawn from, who had it already and whose copy had expired, or why nothing
    was withdrawn."""
    mid = call.body["message_id"]
    if not is_message_id(mid):
        return taken(MESSAGE_ID_SHAPE)
    try:
        user = operator_id()
    except Exception as exc:
        _log_once(exc, "reading the operator's user id failed")
        return taken(RECORD_UNREADABLE, OUTCOME_FAILED)
    if user is None:
        return taken(OPERATOR_UNKNOWN)
    try:
        result = api.delete(api.Sender.operator(user), mid, timeout_s=ACT_TIMEOUT_S)
    except Exception as exc:
        _log_once(exc, "the page's take-back failed")
        return taken(PAGE_ERROR, OUTCOME_UNKNOWN)
    return {"outcome": result.outcome, "withdrawn": list(result.withdrawn),
            "delivered": list(result.delivered), "expired": list(result.expired),
            "refusal": None if result.refusal is None else {"code": result.refusal.code}}


__all__ = ["ACT_TIMEOUT_S", "MESSAGE_ID_SHAPE", "OPERATOR_UNKNOWN", "PAGE_ERROR",
           "RECORD_UNREADABLE", "REQUEST_SHAPE", "answered", "check", "operator_id",
           "page_person",
           "refused", "send", "take_back", "taken"]
