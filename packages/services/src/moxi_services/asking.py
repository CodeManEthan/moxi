"""The launcher's ask, added to services' own request for a turn-on.

services' request (`approvals`) is the same with the launcher or without it: one a row,
with its code and every reader of it (`--approved comms:<id>`, the prompt-approval guard,
`approve` at the terminal). Where the launcher answers at `LAUNCHER_INTERFACE`, an agent's
turn-on that is refused also asks the operator through it (`ask`), and the request keeps
the id of that ask (`store.Request.rid`). A yes by either way counts, and the operator's
last act on the row ends both.

- **The launcher's digest** (`launcher_digest`) is a hash of the row's id, the row's
  digest and the id of services' request, so a yes there belongs to one request of one
  row: two rows with one command don't share it, and a yes to an ended request fits no
  later one (`fits`).
- **Record first, then ask.** The request is written under the core lock before the
  launcher is asked. One asking runs at a time for a row, under a lock of its own in
  services' state (`ASK_WAIT_S`); the one that waits finds the ask the first added and
  sends nothing. The id is added under the core lock again, and only while that request is
  still the open one; else the launcher's request is ended.
- **When it asks.** Where the request has no ask that can still be answered
  (`ANSWERABLE`): none yet, an expired one, one the launcher doesn't know. Never for words
  longer than the launcher's own `words_limit()`, and never with `--request`.
- **Letting go** (`let_go`). An ended request's id stays on it until the launcher let
  it go: its answer is read once more, a no services hadn't seen is recorded as a decline
  where services itself ended the request and the operator hasn't acted on the row since,
  and then `end_approval`. Each changing `moxi services` command and each pass of the
  watch tries what is left.

Without the launcher, or with one that lacks the interface, nothing here asks or reads,
and services does what it does without it.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass

import moxi.files
from moxi.paths import Layout

from . import approvals, store
from .rows import MODULE

#: The module services asks through, and the interface whose calls it uses.
LAUNCHER, LAUNCHER_INTERFACE = "launcher", 12
#: The module name services asks as.
ASKER = "services"
#: Seconds a second asking for one row waits for the first before it sends nothing.
ASK_WAIT_S = 20.0
#: The lock file of one row's asking, in services' state.
ASK_LOCK = "asking-{}.lock"
#: The launcher states in which an ask can still be answered, and those that hold a yes.
ANSWERABLE = frozenset({"allowed", "asked", "untold"})
YES_STATES = frozenset({"allowed", "used"})
#: Who a launcher's answer is recorded as given by when it names no one.
BY_LAUNCHER = "the operator, through the launcher"
#: The reasons services itself ends a request for: a no read from its ask is kept.
OWN_ENDS = frozenset({approvals.ENDED_CHANGED, approvals.ENDED_REMOVED,
                      approvals.ENDED_SWITCHED})


def launcher():
    """The launcher's API at `LAUNCHER_INTERFACE`, or None where it isn't installed, is
    older, or won't load."""
    import moxi.modules

    try:
        found = moxi.modules.load(LAUNCHER, interface=LAUNCHER_INTERFACE)
    except Exception:  # noqa: BLE001 -- a launcher that won't load asks nothing
        return None
    return found.api if found.state == "present" and found.api is not None else None


def launcher_digest(row_id: str, digest: str, request_id: str) -> str:
    """The digest the launcher gets for services' request `request_id` of row `row_id` at
    the row's digest `digest`."""
    body = json.dumps([row_id, digest, request_id])
    return "services:" + hashlib.sha256(body.encode("utf-8")).hexdigest()


def fits(request: store.Request | None, answer) -> bool:
    """Whether the launcher's request `answer` was asked for services' request
    `request`."""
    return (request is not None and answer is not None
            and getattr(answer, "digest", None)
            == launcher_digest(request.row, request.digest, request.id))


def _line(exc: BaseException) -> str:
    return " ".join(str(exc).split()) or type(exc).__name__


def read(api, rid: str | None):
    """The launcher's read of its request `rid`, its answer read first; None when there is
    no id or the read fails."""
    if api is None or not rid:
        return None
    try:
        return api.read_approval(ASKER, rid)
    except Exception:  # noqa: BLE001 -- a read that fails is no answer
        return None


def heard(api, row_id: str, rid: str | None = None):
    """The launcher's read of the ask `rid` (`--request`), else of the one on row
    `row_id`'s open request; None without the launcher or an ask."""
    if api is None:
        return None
    if rid is None:
        waiting = store.read_ledger().waiting(row_id)
        rid = waiting.rid if waiting is not None else None
    return read(api, rid)


def take(api, answer) -> bool:
    """Take the launcher's yes `answer` once (`use_approval`). One that reads as used
    while services' request is still open is from a run that stopped before it recorded
    the approval: it is given back and taken again."""
    try:
        used = api.use_approval(ASKER, answer.id, answer.digest)
        if used.outcome == "refused" and used.stopped == "used":
            api.free_approval(ASKER, answer.id)
            used = api.use_approval(ASKER, answer.id, answer.digest)
    except Exception:  # noqa: BLE001 -- a use that fails turns nothing on
        return False
    return used.outcome == "used"


def stamp_of(when: object) -> str:
    """A launcher's time as services stores one; now when it can't be read."""
    seconds = approvals.instant(when)
    return store.now() if seconds is None else store.stamp(seconds)


# --- asking -------------------------------------------------------------------------------

@dataclass(frozen=True)
class Asked:
    """What `ask` did: the launcher's request (None when none was asked or found), why
    there is none, and whether another agent's asking held this one off."""

    approval: object | None = None
    why: str | None = None
    busy: bool = False


def _row_lock(row_id: str) -> AbstractContextManager[None]:
    """The lock of row `row_id`'s asking, waited for `ASK_WAIT_S` seconds."""
    safe = re.sub(r"[^a-z0-9_-]", "_", row_id)
    state_dir = Layout(MODULE).state_dir()
    state_dir.mkdir(parents=True, exist_ok=True)
    return moxi.files.lock(state_dir / ASK_LOCK.format(safe), timeout_s=ASK_WAIT_S)


def ask(api, row, request: store.Request, *,
        locked: Callable[[], AbstractContextManager[None]]) -> Asked:
    """Add the launcher's ask to row `row`'s open request `request`, unless an ask that
    can still be answered is on it already, which is given back. `locked` takes the core
    lock (the module doc's order)."""
    try:
        with _row_lock(row.id):
            return _ask(api, row, request, locked=locked)
    except moxi.files.LockTimeout:
        return Asked(why="another agent is asking the operator about it now", busy=True)
    except OSError as exc:
        return Asked(why=f"the asking lock can't be taken ({_line(exc)})")


def _ask(api, row, request: store.Request, *,
         locked: Callable[[], AbstractContextManager[None]]) -> Asked:
    waiting = store.read_ledger().waiting(row.id)
    if waiting is None or waiting.digest != request.digest:
        return Asked(why="the request ended while it was being asked")
    if waiting.rid:
        found = read(api, waiting.rid)
        if found is not None and found.state in ANSWERABLE and fits(waiting, found):
            return Asked(found)
    try:
        limit = int(api.words_limit())
    except Exception as exc:  # noqa: BLE001 -- a launcher that can't say is no ask
        return Asked(why=f"the launcher can't say how long a request may be ({_line(exc)})")
    if len(waiting.block) > limit:
        return Asked(why=f"the request is {len(waiting.block)} characters, and the launcher "
                         f"takes {limit}")
    digest = launcher_digest(row.id, waiting.digest, waiting.id)
    try:
        approval = api.ask_approval(ASKER, waiting.block, digest,
                                    ["moxi", "services", "enable", row.id])
    except Exception as exc:  # noqa: BLE001 -- the launcher's refusal is no ask
        return Asked(why=f"the launcher refused the request ({_line(exc)})")
    rid = getattr(approval, "id", None)
    if not rid:
        said = [str(line) for line in getattr(approval, "lines", ()) or ()]
        return Asked(why=said[0] if said else "the launcher gave no request back")
    with locked():
        noted = store.write(lambda conn: store.set_rid(conn, waiting.id, rid))
    if not noted:
        _end(api, rid, "services' request was no longer open")
        return Asked(why="the request ended while it was being asked")
    return Asked(approval)


def _end(api, rid: str, why: str) -> bool:
    """`end_approval` of `rid`: True once the launcher holds it as over."""
    try:
        ended = api.end_approval(ASKER, rid, why)
    except Exception:  # noqa: BLE001 -- left for the next try
        return False
    return getattr(ended, "outcome", None) in ("ended", "refused")


# --- letting go ---------------------------------------------------------------------------

def _acted_since(ledger: store.Ledger, request: store.Request) -> bool:
    """Whether the operator approved or declined row `request.row` since `request`
    ended."""
    ended = request.ended or ""
    return (any(a.row == request.row and a.given >= ended for a in ledger.approvals)
            or any(d.row == request.row and d.declined >= ended for d in ledger.declines))


def let_go(lines: list[str] | None = None, *, api=...) -> int:
    """Let the launcher's requests of ended requests go (the module doc): how many are
    left. Never raises."""
    lines = [] if lines is None else lines
    try:
        ledger = store.read_ledger()
    except Exception as exc:  # noqa: BLE001 -- left for the next try
        lines.append(f"services: the launcher's requests were not let go: {_line(exc)}")
        return 0
    pending = ledger.to_let_go()
    if not pending:
        return 0
    api = launcher() if api is ... else api
    if api is None:
        return len(pending)
    left = 0
    for request in pending:
        try:
            _let_go_one(api, ledger, request)
        except Exception as exc:  # noqa: BLE001 -- left for the next try
            lines.append(f"services: launcher request {request.rid} is still to be let go: "
                         f"{_line(exc)}")
            left += 1
            continue
        if not store.read_ledger().request(request.id).rid_gone:
            lines.append(f"services: launcher request {request.rid} is still to be let go")
            left += 1
    return left


def _let_go_one(api, ledger: store.Ledger, request: store.Request) -> None:
    if request.end_reason in OWN_ENDS:
        found = read(api, request.rid)
        if (found is not None and found.state == "refused" and fits(request, found)
                and not _acted_since(ledger, request)):
            at, by = stamp_of(found.at), found.by or BY_LAUNCHER
            store.write(lambda conn: store.set_decline(conn, request.row, request.digest,
                                                       by=by, at=at))
    if _end(api, request.rid, request.end_reason or "services' request ended"):
        store.write(lambda conn: store.set_rid_gone(conn, request.rid))


# --- the text -----------------------------------------------------------------------------

def _typed(api):
    try:
        return api.typed_yes()
    except Exception:  # noqa: BLE001 -- a read that fails is a no
        return None


def _where(approval) -> str:
    rid = approval.id
    said = [str(line) for line in getattr(approval, "lines", ()) or ()]
    if approval.state == "untold":
        why = next((line.removeprefix("no-door: ") for line in said
                    if line.startswith("no-door: ")), approval.why or "no door took it")
        return f"Through the launcher: request {rid}, which reached no door ({why})."
    first = next((line for line in said if line.startswith(f"request {rid}")), None)
    return f"Through the launcher: {first or f'request {rid}, {approval.state}'}."


def _unqualified(name: object) -> str:
    return str(name or "").split("@")[0]


def refusal(api, row, request: store.Request, approval, *,
            asker_kind: str | None) -> list[str]:
    """The refusal of an agent's turn-on that the launcher was asked about, line by line:
    the block, where the ask went, and each way that works here, a plain yes shutting out
    the code for the same way."""
    from . import prompt_approval

    name, rid, code_words = approvals.arg(row), approval.id, request.code
    out = [f"{row.id} needs the operator's approval to turn on. They are asked for "
           "exactly this:", "", *request.block.split("\n"), "", _where(approval)]
    replies = getattr(approval, "replies", False) is True
    if replies:
        out.append("They can answer there with a plain yes.")
    typed = _typed(api)
    if typed is not None and typed.found and typed.window:
        out.append(f"They can say yes to you here. Then run: moxi launcher answer {rid} yes "
                   '--said "THEIR WORDS"')
    elif prompt_approval.typed_yes_works():
        out.append(f'They can say "approve {code_words}" to you here. Then run this '
                   "command again.")
    link = approvals.chat_link()
    identity = getattr(link, "identity", None)
    chat_door = replies and bool(identity) and _unqualified(approval.door) == _unqualified(
        identity)
    if approvals.chat_linked() and not chat_door:
        out.append(f'They can say "approve {code_words}" in the chat. Then run: moxi '
                   f"services enable {name} --approved comms:ID")
    if not replies and approvals.person_mark():
        out.append(f'They can say "approve {code_words}" in a comms message of their own. '
                   f"Then run: moxi services enable {name} --approved comms:ID")
    out.append(f"At their own terminal: moxi services approve {name}")
    out.append(f"After a yes, run: moxi services enable {name} --request {rid}")
    if asker_kind != store.ASKER_COMMS:
        out.append("Nobody can tell you when they answer, so run that once they say they "
                   "have.")
    return out


def unasked_line(why: str | None) -> list[str]:
    """The line a refusal gains when the launcher is installed and wasn't asked."""
    return [] if not why else ["", f"The launcher was not asked: {why}."]


def not_fit(row, rid: str) -> Sequence[str]:
    """The refusal of `--request RID` that fits no open request of row `row`."""
    return (f"{row.id}: request {rid} is not the open request's; nothing is turned on. "
            "Run it without --request to ask again.",)


__all__ = [
    # keep-sorted start
    "ANSWERABLE",
    "ASKER",
    "ASK_LOCK",
    "ASK_WAIT_S",
    "Asked",
    "BY_LAUNCHER",
    "LAUNCHER",
    "LAUNCHER_INTERFACE",
    "OWN_ENDS",
    "YES_STATES",
    "ask",
    "fits",
    "heard",
    "launcher",
    "launcher_digest",
    "let_go",
    "not_fit",
    "read",
    "refusal",
    "stamp_of",
    "take",
    "unasked_line",
    # keep-sorted end
]
