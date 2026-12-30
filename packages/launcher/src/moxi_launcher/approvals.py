"""A module's request for one act of the user's: any Moxi module asks the user through the
launcher, and an agent does that act once after the user's yes (interface 11; interface
12 adds who may answer, `typed_yes`, `Approval.replies` and `.door`, `end_approval` and
words up to `words_limit()`).

    ask_approval(module, words, digest, command) -> Approval
    read_approval(module, request) -> Approval
    use_approval(module, request, digest) -> Approval
    free_approval(module, request) -> Approval
    end_approval(module, request, why) -> Approval
    typed_yes() -> TypedYes

The launcher owns the request, its door, the reading of its answer and the one use; the
module owns the act: the words the user is asked, its digest of the act and of the state
the act depends on, and doing it.

**The row** is a `declarations` row of kind `request` (`store.REQUEST_KIND`), named
`<module>`, that no launch takes: `allow_module` the module that asks, `allow_digest` its
digest, `allow_question` its words and `allow_command` the act's command. The words are
the module's, written from what it will do; no verb of the launcher writes them, so an
agent's text reaches them only through a module that passes it on.

**Asking** (`ask_approval`) records the row `asked` and sends it by the allow list's first
door that can tell the user (`allow.ask`), as the calling session's comms name; the
launcher adds who asks, the folder, the host, the id, when it stops waiting and the door's
answer line. With no door it answers `no-door` with the reason and the id, nothing waits,
and the row stays `untold`: a yes the user gives in the session can still be quoted. The
same asker asking again for the same module and digest, while its request waits at a door
or its yes is unused and in time, gets that request back (`again`): the user is not asked
twice.

**Long words** (up to `words_limit()`, ten parts of `allow.PART_CAP`): words longer than
one message takes go out whole, in numbered parts that take no reply, before a question
of their own that names what is asked, how many parts there are and that a yes is to all
of it. Such a row is recorded `untold` and reads `asked` only once its question went;
each part is noted as soon as comms took it, and the first part not taken leaves the row
`untold` with that part named, so asking again sends the parts not taken, then the
question (all of them again to a door that changed). One call at a time finds or makes
such a request and sends it, by the row: a call with words that fit one message waits
for that call too when the open request it finds goes out in parts.

**The answer** is the allow list's, held to a stricter rule (interface 12): a yes counts
only as a whole message of the person's, sent after the request, that says yes and
nothing else. So a reply on the user's own lane (tier `operator`) counts only with comms'
person mark (`attributed`'s `person`, comms interface 11); a reply by any other door,
an agent's included, only with the person's words quoted, as a chat's; `moxi launcher
answer ID yes|no` only where the core's person test holds (`moxi.terminal.person`); and a
yes the user typed to the agent, quoted with `moxi launcher answer ID yes --said WORDS`
(`answer_said`), only when the words find, in Claude Code's own record of this session,
a message the person sent at or after the request that says a plain yes as a whole
(`allow.check_typed`). Whatever falls short answers nothing: nothing is recorded, and the
refusal (exit 3) says why and where an answer can still count. The door is read first,
so a no there wins. The queue's tick reads every request always and tells the asker
once (`told_words`). `allow.enabled` is not read here; `allow.door` and `allow.wait_hours`
are, as set or as shipped.

**Two times**, both `allow.wait_hours`: unanswered, a request expires that long after it
was asked; a yes not used expires that long after it was given. The second is worked out
when read (`expired`), never written over the yes.

**Using it** (`use_approval`) marks the row used in one guarded write (`store.use_request`),
only for this module's row, this digest, a yes, unused and in time; of two callers at once,
one gets it. Any other is refused with the state that stopped it. **Freeing it**
(`free_approval`) makes a used row unused again, for a module refused before it changed
anything; the yes keeps its time, so freeing makes it last no longer.

**Ending it** (`end_approval`) closes a module's own request that waits, is `untold`, or
holds an unused yes: the row is recorded `expired` with `allow_why` `ended: WHY`, read
back as `ended`; no answer is read after that, it is never given back as `again`, and the
asker is told once.

An id of another module, of a launch or of a change of the list reads `unknown`.

These checks guide agents that follow their rules; they are not a security boundary.
"""

from __future__ import annotations

import json
import os
import re
import threading
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from moxi import exit as exits
from moxi import files
from moxi import store as core_store

from . import allow, catalog, store
from .listeners import REQUEST_ENV

__all__ = [
    # keep-sorted start
    "AGAIN",
    "ASKED",
    "Approval",
    "ENDED",
    "FREED",
    "NO_DOOR",
    "OTHER_DIGEST",
    "READ",
    "REFUSED",
    "SaidNotRequest",
    "TypedYes",
    "UNCHECKED",
    "UNKNOWN",
    "UNUSED",
    "USED",
    "answer_said",
    "ask_approval",
    "command_of",
    "end_approval",
    "free_approval",
    "not_counted",
    "read_approval",
    "told_words",
    "typed_yes",
    "use_approval",
    "words_limit",
    # keep-sorted end
]

#: The outcomes of a call: a request sent, the asker's own request given back, no door,
#: a read, a use taken, a use given back, and a use or a free refused.
ASKED, AGAIN, NO_DOOR, READ, FREED, REFUSED = (
    "asked", "again", "no-door", "read", "freed", "refused")
#: The states that are no `allow` state: a used row, an id that reads as none of this
#: module's, and what stopped a use or a free besides a row's state.
USED, UNKNOWN, OTHER_DIGEST, UNUSED = "used", "unknown", "other-digest", "unused"
#: A request its asker ended (a state and an outcome), and a quoted yes recorded without
#: the person's message found (what stops its use).
ENDED, UNCHECKED = "ended", "unchecked"
#: The `events` kind that keeps that the asker of an ended request was told.
ENDED_TOLD = "approval-ended"
#: What a request whose words go out in parts reads while they are sent, and how long a
#: second call waits for the first to send them.
PARTS_WHY = "its words are being sent in parts"
PARTS_WAIT_S = 20.0

#: A module's name, its digest and the words it asks, as these calls take them.
_MODULE = re.compile(r"[a-z][a-z0-9_-]{0,39}")
_DIGEST = re.compile(r"[A-Za-z0-9._:+/=-]{1,256}")
#: The words go out in up to `allow.PARTS_CAP` parts of `allow.PART_CAP` characters.
WORDS_CAP = allow.PART_CAP * allow.PARTS_CAP
COMMAND_CAP = 64
#: The most characters of an end's reason kept.
WHY_CAP = 500
#: The modules whose own command, which the request holds, a refusal of a quoted yes
#: names last: services' and the core's.
OWN_COMMAND_MODULES = frozenset({"moxi", "services"})


@dataclass(frozen=True)
class Approval:
    """What one call found of a request: its id (None where the id was not given back),
    the module, the state (`asked`, `untold`, `allowed`, `refused`, `expired`, `ended`,
    `used` or `unknown`), the call's outcome, and for a refused use or free what `stopped`
    it. Then the row's digest and the module's words (`question`); the answer's words, its
    message id or pointer (`reply`), who answered and when; for a quoted yes who quoted it
    and `found` or `unchecked` with the reason; until when it holds (`until`: an asked
    request's end, or an unused yes's); the command the asker runs, `--request ID` added
    and quoted for this system; why no request reached the user (or why it was ended);
    what the reader said; whether a reply at the door is read (`replies`: false for a
    notice, a door set to `terminal`, nothing sent, and a request no longer asked), and
    who that door is (`door`, where `replies`). From interface 14: who is told of its
    answer (`asker`, None while no agent asks it), and for `no-door` whether a later call
    may still send it (`later`: comms down or the send failed, rather than no way)."""

    id: str | None
    module: str
    state: str
    outcome: str
    stopped: str | None = None
    digest: str | None = None
    question: str | None = None
    words: str | None = None
    reply: str | None = None
    by: str | None = None
    at: str | None = None
    quoted_by: str | None = None
    quote_check: str | None = None
    until: str | None = None
    command: str | None = None
    why: str | None = None
    lines: tuple[str, ...] = ()
    replies: bool = False
    door: str | None = None
    asker: str | None = None
    later: bool = False

    def as_json(self) -> dict[str, Any]:
        data = asdict(self)
        data["lines"] = list(self.lines)
        return data


class SaidNotRequest(catalog.Refused):
    """`answer ID yes --said` for a launch's or a change's request, which their own
    commands quote."""

    code = "said-not-request"

    def __init__(self, row: store.Declaration):
        rid = row.declaration_id
        change = row.kind == store.CHANGE_KIND
        command = (f"moxi launcher allow --request {rid}" if change
                   else f"moxi launcher run --declaration {rid} [what the launch takes]")
        what = "a change of the allow list" if change else "a launch"
        super().__init__("said", f"answer --said is for a module's request, and {rid} is "
                                 f"{what}'s",
                         f'quote the yes on the command that uses it: {command} --said '
                         '"THEIR WORDS"')


# -- checks --------------------------------------------------------------------------------


def _check_module(module: object) -> str:
    if not isinstance(module, str) or not _MODULE.fullmatch(module):
        raise catalog.BadValue("module", f"{module!r} is no module name",
                               "name the module as Moxi does: lowercase letters, digits, "
                               "- and _, starting with a letter")
    return module


def _check_digest(digest: object) -> str:
    if not isinstance(digest, str) or not _DIGEST.fullmatch(digest):
        raise catalog.BadValue("digest", "the digest is no digest",
                               "give the module's own digest of the act: 1 to 256 "
                               "letters, digits and ._:+/=-")
    return digest


def _check_words(words: object) -> str:
    text = words.strip() if isinstance(words, str) else ""
    if not text or len(text) > WORDS_CAP or "\x00" in text:
        raise catalog.BadValue("words", "the words asked are empty, hold a NUL or are "
                                        f"longer than {WORDS_CAP} characters",
                               "say in a few plain words what the act will do")
    return text


def _check_command(command: object) -> list[str]:
    argv = list(command) if isinstance(command, (list, tuple)) else []
    if (not argv or len(argv) > COMMAND_CAP
            or not all(isinstance(word, str) and word and "\x00" not in word
                       for word in argv)):
        raise catalog.BadValue("command", "the command is no list of arguments",
                               "give the act's command as a list of non-empty strings, "
                               "its program first")
    return argv


def _id(request: object) -> str:
    return request if isinstance(request, str) else ""


# -- the row -------------------------------------------------------------------------------


def _get(request: str) -> store.Declaration | None:
    try:
        conn = store.connect(create=False)
    except core_store.StoreError as exc:
        if isinstance(exc, core_store.StoreTooNew):
            raise
        return None
    try:
        return store.get_declaration(conn, request)
    finally:
        conn.close()


def _row(module: str, request: str) -> store.Declaration | None:
    """`module`'s request `request`, or None for any other id."""
    row = _get(request) if request else None
    if row is None or row.kind != store.REQUEST_KIND or row.allow_module != module:
        return None
    return row


def _given(row: store.Declaration) -> datetime:
    return store.parse_time(row.allow_at or row.created_at)


def _ended(row: store.Declaration) -> bool:
    return (row.allow == allow.EXPIRED
            and str(row.allow_why or "").startswith(allow.ENDED_WHY))


def _state(row: store.Declaration, found: Mapping[str, Any], at: datetime) -> str:
    if row.request_id is not None:
        return USED
    if _ended(row):
        return ENDED
    if (row.allow == allow.ALLOWED
            and at - _given(row) > timedelta(hours=allow.wait_hours(found))):
        return allow.EXPIRED
    return str(row.allow)


def _until(row: store.Declaration, state: str, found: Mapping[str, Any]) -> str | None:
    if state in (allow.ASKED, allow.UNTOLD):
        return store.stamp(allow.until_of(row, found))
    if state == allow.ALLOWED:
        return store.stamp(_given(row) + timedelta(hours=allow.wait_hours(found)))
    return None


def command_of(row: store.Declaration, *, windows: bool | None = None) -> str:
    """The command the asker of request `row` runs after a yes: the module's, with
    `--request ID` added, quoted for this system's shell (PowerShell on Windows)."""
    from .api import _shell_command

    try:
        argv = [str(word) for word in json.loads(row.allow_command or "[]")]
    except ValueError:
        argv = []
    return _shell_command([*argv, "--request", row.declaration_id], windows=windows)


def _approval(row: store.Declaration, found: Mapping[str, Any], at: datetime, *,
              outcome: str, stopped: str | None = None,
              lines: Sequence[str] = (), later: bool = False) -> Approval:
    state = _state(row, found, at)
    replies = (state == allow.ASKED and str(row.allow_ask or "").isdigit()
               and bool(row.allow_door) and row.allow_door != allow.TERMINAL)
    return Approval(
        id=row.declaration_id, module=str(row.allow_module), state=state, outcome=outcome,
        stopped=stopped, digest=row.allow_digest, question=row.allow_question,
        words=row.allow_words, reply=row.allow_reply, by=row.allow_by, at=row.allow_at,
        quoted_by=row.allow_quoted_by, quote_check=row.allow_quote_check,
        until=_until(row, state, found), command=command_of(row), why=row.allow_why,
        lines=tuple(lines), replies=replies, door=row.allow_door if replies else None,
        asker=allow.asker_of(row), later=later)


def _unknown(module: str, request: str, *, outcome: str) -> Approval:
    return Approval(id=request or None, module=module, state=UNKNOWN, outcome=outcome,
                    stopped=UNKNOWN if outcome == REFUSED else None,
                    lines=(f"{module} has no request {request}",))


def _settings(found: Mapping[str, Any] | None, at: datetime | None
              ) -> tuple[Mapping[str, Any], datetime]:
    return (allow.current() if found is None else found,
            at or datetime.now(timezone.utc))


# -- the four calls ------------------------------------------------------------------------


def ask_approval(module: str, words: str, digest: str, command: Sequence[str], *,
                 found: Mapping[str, Any] | None = None, api: Any = ...,
                 env: Mapping[str, str] | None = None, work_dir: str | None = None,
                 at: datetime | None = None, no_agent: bool = False) -> Approval:
    """Ask the user, for `module`, the words `words` about the act `digest` names, which
    `command` does after a yes (module doc). Its outcome is `asked`, `again` (the open
    request for the same module and digest, whoever asked it, given back) or `no-door`
    (the row kept `untold`, with `why`; with no row at all where `later` is false and no
    agent asks). An open request is never asked twice and never gets a new id: one that
    reached no door is sent now, and one no agent asks takes the calling agent as its
    asker. With `no_agent` (interface 14) nobody in a session asks: the request goes by
    `allow.ask_unattended`, and nobody is told of its answer. A request whose words are
    longer than one message takes (`allow.PART_CAP`) goes out in parts before the
    question, and only a call that holds the parts lock makes such a request or sends
    it, whatever the length of its own words: a call with shorter words that meets one
    still untold takes the lock and reads the open requests again. A call that waits
    past `PARTS_WAIT_S` for another gets `no-door` for later. Raises `catalog.BadValue`
    for a module name, words, digest or command of the wrong shape."""
    from . import first

    _check_module(module)
    question = _check_words(words)
    _check_digest(digest)
    argv = _check_command(command)
    found, at = _settings(found, at)
    env = os.environ if env is None else env
    by = None if no_agent else first.actor(env)
    keys = ([] if no_agent else
            allow.shown_keys(_session_id(env), first.comms_name(env)))
    try:
        if len(question) <= allow.PART_CAP:
            try:
                return _ask(module, question, digest, argv, found=found, api=api,
                            env=env, work_dir=work_dir, at=at, by=by, keys=keys,
                            no_agent=no_agent, locked=False)
            except _NeedsLock:
                pass
        with _parts_lock():
            return _ask(module, question, digest, argv, found=found, api=api, env=env,
                        work_dir=work_dir, at=at, by=by, keys=keys, no_agent=no_agent,
                        locked=True)
    except files.LockTimeout:
        return _busy(module, digest, found, at)


class _NeedsLock(Exception):
    """A call that holds no parts lock met a request whose words go out in parts, before
    it sent or wrote anything."""


def _ask(module: str, question: str, digest: str, argv: list[str], *,
         found: Mapping[str, Any], api: Any, env: Mapping[str, str],
         work_dir: str | None, at: datetime, by: str | None, keys: Sequence[str],
         no_agent: bool, locked: bool) -> Approval:
    """`ask_approval` once its arguments are checked: the open request of `module` and
    `digest` given back or sent, else a new one made and sent. Without `locked` (the
    parts lock held) it raises `_NeedsLock` where it would make or send a request in
    parts."""
    conn = store.connect()
    try:
        waiting = store.requests_open(conn, module=module, digest=digest)
    finally:
        conn.close()
    for row in waiting:
        if row.allow == allow.UNTOLD:
            if at >= allow.until_of(row, found):
                continue
            if allow.in_parts(row) and not locked:
                raise _NeedsLock
            row = _take_on(row, by, keys, at)
            return _send(row, found, at, api=api, work_dir=work_dir, no_agent=no_agent)
        answer = allow.answer_of(row, found=found, api=api, at=at)
        if _state(answer.row, found, at) in (allow.ASKED, allow.ALLOWED):
            now = _take_on(answer.row, by, keys, at)
            return _approval(now, found, at, outcome=AGAIN, lines=answer.lines)
    if no_agent:
        try:
            allow.unattended_door(found, api)
        except allow.NoDoorForGood as exc:
            return Approval(id=None, module=module, state=UNKNOWN, outcome=NO_DOOR,
                            why=exc.problem, lines=(f"no-door: {exc.problem}", exc.hint))
        except allow.NoDoor:
            pass
    created = store.now()
    long = len(question) > allow.PART_CAP
    if long and not locked:
        raise _NeedsLock
    conn = store.connect()
    try:
        row = store.add_declaration(
            conn, name=f"<{module}>", by=by or module, owner="none",
            kind=store.REQUEST_KIND, seat=False, new=False,
            actor_request_id=None if no_agent else env.get(REQUEST_ENV) or None,
            at=created,
            allow={"allow": allow.UNTOLD if long else allow.ASKED,
                   "allow_why": PARTS_WHY if long else None,
                   "allow_module": module, "allow_digest": digest,
                   "allow_question": question, "allow_command": json.dumps(argv),
                   "allow_asker": by,
                   "allow_shown": allow.with_shown({}, keys, store.parse_time(created))})
    finally:
        conn.close()
    return _send(row, found, at, api=api, work_dir=work_dir, no_agent=no_agent)


def _session_id(env: Mapping[str, str]) -> str | None:
    """The id of the session that runs this, where it can be read."""
    try:
        return allow.session_here(env).session_id
    except Exception:  # noqa: BLE001 -- no id: the agent is known by its name alone
        return None


def _take_on(row: store.Declaration, by: str | None, keys: Sequence[str],
             at: datetime) -> store.Declaration:
    """Note that the agent `by`, known by `keys`, was shown the open request `row` at
    `at`, and make it the asker of one no agent asked. A row recorded before the sessions
    shown were kept, and a call no agent makes, are left as they are."""
    if by is None or allow.shown_of(row) is None:
        return row
    values: dict[str, Any] = {"allow_shown": allow.with_shown(allow.shown_of(row), keys,
                                                              at)}
    if not row.allow_asker:
        values["allow_asker"] = by
    if values["allow_shown"] == row.allow_shown and len(values) == 1:
        return row
    conn = store.connect()
    try:
        store.set_allow(conn, row.declaration_id,
                        states=(allow.ASKED, allow.UNTOLD, allow.ALLOWED), **values)
        return store.get_declaration(conn, row.declaration_id) or row
    finally:
        conn.close()


#: The threads of this process that ask a long request queue here, since the file lock
#: is the process's own.
_PARTS_THREADS = threading.Lock()


@contextmanager
def _parts_lock() -> Iterator[None]:
    """Held while one call finds or makes a request whose words go out in parts and sends
    it: by one thread of one process at a time, freed when the process dies;
    `files.LockTimeout` after `PARTS_WAIT_S`."""
    path = store.path().with_name("parts.lock")
    if not _PARTS_THREADS.acquire(timeout=PARTS_WAIT_S):
        raise files.LockTimeout(path, None)
    try:
        with files.lock(path, timeout_s=PARTS_WAIT_S):
            yield
    finally:
        _PARTS_THREADS.release()


def _busy(module: str, digest: str, found: Mapping[str, Any], at: datetime) -> Approval:
    """`no-door`, for later, while another call sends a long request of `module` and
    `digest`: its row where there is one by now."""
    lines = ("no-door: another call is sending this request's parts now",
             "ask again in a minute")
    conn = store.connect()
    try:
        waiting = store.requests_open(conn, module=module, digest=digest)
    finally:
        conn.close()
    if waiting:
        return _approval(waiting[0], found, at, outcome=NO_DOOR, lines=lines, later=True)
    return Approval(id=None, module=module, state=UNKNOWN, outcome=NO_DOOR,
                    why=lines[0].removeprefix("no-door: "), lines=lines, later=True)


def _send(row: store.Declaration, found: Mapping[str, Any], at: datetime, *, api: Any,
          work_dir: str | None, no_agent: bool) -> Approval:
    """Send request `row`, new or `untold`, by the asking agent's doors or, with
    `no_agent`, by `allow.ask_unattended`; outcome `asked`, else `no-door`. A request
    whose words go out in parts (`allow.in_parts`) reads `untold` until its question
    went."""
    if row.allow == allow.UNTOLD and not allow.in_parts(row):
        conn = store.connect()
        try:
            store.set_allow(conn, row.declaration_id, states=(allow.UNTOLD,),
                            allow=allow.ASKED, allow_why=None)
            row = store.get_declaration(conn, row.declaration_id) or row
        finally:
            conn.close()
    try:
        if no_agent:
            asked = allow.ask_unattended(row, found=found, api=api)
        else:
            asked = allow.ask(row, found=found, api=api, work_dir=work_dir)
    except allow.NoDoor as exc:
        now = _get(row.declaration_id) or row
        return _approval(now, found, at, outcome=NO_DOOR,
                         lines=(f"no-door: {exc.problem}", exc.hint),
                         later=not isinstance(exc, allow.NoDoorForGood))
    lines = [f"request {row.declaration_id}: {allow.where_words(asked.row)}"]
    taken = allow.parts_held(asked.row).get("taken") or {}
    if taken:
        lines.append(f"its words went first in {len(taken)} parts: "
                     + ", ".join(f"comms:{taken[k]}" for k in sorted(taken, key=int)))
    if no_agent and not asked.replies:
        lines.append(f"no reply is read: {asked.row.allow_why}")
    if asked.ring:
        lines.append(asked.ring)
    return _approval(asked.row, found, at, outcome=ASKED, lines=lines)


def read_approval(module: str, request: str, *, found: Mapping[str, Any] | None = None,
                  api: Any = ..., at: datetime | None = None) -> Approval:
    """Read the answer to `module`'s request `request` first, then give its state and
    record (module doc); outcome `read`. Any other id reads `unknown`."""
    _check_module(module)
    request = _id(request)
    row = _row(module, request)
    if row is None:
        return _unknown(module, request, outcome=READ)
    found, at = _settings(found, at)
    answer = allow.answer_of(row, found=found, api=api, at=at)
    return _approval(answer.row, found, at, outcome=READ, lines=answer.lines)


def use_approval(module: str, request: str, digest: str, *,
                 found: Mapping[str, Any] | None = None, api: Any = ...,
                 at: datetime | None = None) -> Approval:
    """Mark `module`'s request `request` used, once, after reading its answer: outcome
    `used` when this call took it, else `refused` with what `stopped` it (`unknown`,
    `used`, `asked`, `untold`, `refused`, `expired`, `ended`, `other-digest`, or
    `unchecked` for a quoted yes whose message wasn't found)."""
    _check_module(module)
    _check_digest(digest)
    request = _id(request)
    row = _row(module, request)
    if row is None:
        return _unknown(module, request, outcome=REFUSED)
    found, at = _settings(found, at)
    answer = allow.answer_of(row, found=found, api=api, at=at)
    if (answer.row.allow == allow.ALLOWED and answer.row.allow_quoted_by
            and answer.row.allow_quote_check != "found"):
        return _approval(answer.row, found, at, outcome=REFUSED, stopped=UNCHECKED,
                         lines=(*answer.lines, f"request {request} was not used: its yes "
                                               "was quoted without the person's message "
                                               "found"))
    since = store.stamp(at - timedelta(hours=allow.wait_hours(found)))
    conn = store.connect()
    try:
        took = store.use_request(conn, request, module=module, digest=digest, since=since,
                                 at=store.stamp(at))
        now = store.get_declaration(conn, request) or answer.row
    finally:
        conn.close()
    if took:
        allow.unmark(now, api)
        return _approval(now, found, at, outcome=USED, lines=answer.lines)
    state = _state(now, found, at)
    stopped = state if state != allow.ALLOWED or now.allow_digest == digest else OTHER_DIGEST
    return _approval(now, found, at, outcome=REFUSED, stopped=stopped,
                     lines=(*answer.lines, f"request {request} was not used: {stopped}"))


def free_approval(module: str, request: str, *, found: Mapping[str, Any] | None = None,
                  at: datetime | None = None) -> Approval:
    """Make `module`'s used request `request` unused again, keeping its yes's time:
    outcome `freed`, else `refused` with what `stopped` it (`unknown`, or `unused`)."""
    _check_module(module)
    request = _id(request)
    row = _row(module, request)
    if row is None:
        return _unknown(module, request, outcome=REFUSED)
    found, at = _settings(found, at)
    conn = store.connect()
    try:
        freed = store.release_declaration(conn, request, request)
        now = store.get_declaration(conn, request) or row
    finally:
        conn.close()
    if freed:
        return _approval(now, found, at, outcome=FREED)
    return _approval(now, found, at, outcome=REFUSED, stopped=UNUSED,
                     lines=(f"request {request} was not used",))


def end_approval(module: str, request: str, why: str, *,
                 found: Mapping[str, Any] | None = None, teller: Any = ...,
                 at: datetime | None = None) -> Approval:
    """End `module`'s own request `request` that waits, is `untold` or holds an unused yes,
    for the reason `why`: outcome `ended`, and the asker is told once. For a request that
    is over already, `refused` with the state that stopped it; for any other id,
    `unknown`. Nothing is read from the door first: the asker's end decides."""
    _check_module(module)
    request = _id(request)
    reason = " ".join(str(why or "").split())[:WHY_CAP] or "no reason given"
    row = _row(module, request)
    if row is None:
        return _unknown(module, request, outcome=REFUSED)
    found, at = _settings(found, at)
    state = _state(row, found, at)
    if state in (allow.ASKED, allow.UNTOLD) and at >= allow.until_of(row, found):
        state = allow.EXPIRED
    if state not in (allow.ASKED, allow.UNTOLD, allow.ALLOWED):
        return _approval(row, found, at, outcome=REFUSED, stopped=state,
                         lines=(f"request {request} is over already: {state}",))
    conn = store.connect()
    try:
        ended = store.set_allow(conn, request, states=(state,), allow=allow.EXPIRED,
                                allow_why=allow.ENDED_WHY + reason, allow_at=store.stamp(at))
        now = store.get_declaration(conn, request) or row
        told = ended and store.note_once(conn, ENDED_TOLD, request)
    finally:
        conn.close()
    if not ended:
        state = _state(now, found, at)
        return _approval(now, found, at, outcome=REFUSED, stopped=state,
                         lines=(f"request {request} is over already: {state}",))
    allow.unmark(now, ... if teller is ... else teller)
    lines = [f"request {request}: {allow.state_words(now)}"]
    if told:
        lines.append(_tell_ended(now, teller))
    return _approval(now, found, at, outcome=ENDED, lines=lines)


def _tell_ended(row: store.Declaration, teller: Any) -> str:
    """Tell the asker of the ended request `row`, through comms' teller, and say how it
    went."""
    if teller is ...:
        api, why = allow.comms_api()
        teller = api
    else:
        why = "no teller"
    words = told_words(row) or ""
    asker = allow.asker_of(row)
    if asker is None:
        return "nobody was told: no agent asked it"
    if teller is None:
        return f"{asker} was not told: {why}"
    try:
        teller.tell(allow.MODULE, allow.SENDER,
                    (allow.KEY_SEGMENT, row.declaration_id, ENDED), [asker], words)
    except Exception as exc:  # noqa: BLE001 -- the end stands; the tell is lost
        return f"{asker} was not told: {allow._line(exc)}"
    return f"{asker} was told"


def words_limit() -> int:
    """The most characters the words a module asks may have (`ask_approval`)."""
    return WORDS_CAP


TypedYes = allow.TypedYes


def typed_yes(*, env: Mapping[str, str] | None = None) -> allow.TypedYes:
    """Whether a yes the user types in the session that runs this, from here, can be
    found for a module's request: `found` only in a Claude session whose id, record and
    sending times the launcher can read now, with sessions at `allow.SENT_INTERFACE`;
    `window`, whether a person can type in it (turns' `Session.window`, else a launch the
    launcher started in a terminal or a slot); and why not. It writes nothing; a read
    that raises is a no."""
    return allow.typed_yes(env=env)


# -- the asker's answer and the agent's quote ----------------------------------------------


def told_words(row: store.Declaration) -> str | None:
    """What the asker of request `row` is told of its answer, or None while it waits."""
    rid = row.declaration_id
    if _ended(row):
        return (f"ended: {row.allow_module}'s request {rid} was ended, "
                f"{str(row.allow_why)[len(allow.ENDED_WHY):]}; no answer to it counts now")
    if row.allow == allow.ALLOWED:
        return f"approved: run {command_of(row)}"
    if row.allow == allow.REFUSED:
        return f"refused: {row.allow_module}'s request {rid}, {allow.words_known(row)}"
    if row.allow == allow.EXPIRED:
        return (f"expired: {row.allow_module}'s request {rid} was not answered in time; "
                "ask again")
    return None


def answer_said(request: str, word: str, said: str, *,
                found: Mapping[str, Any] | None = None, api: Any = ...,
                env: Mapping[str, str] | None = None,
                at: datetime | None = None) -> allow.Said:
    """`moxi launcher answer ID yes --said WORDS`: record the yes the user gave this agent
    in its session for a module's request, as `allow.quote` records one, after reading
    the door; a no already there wins. A yes the launcher can't count records nothing and
    exits 3 with `not_counted`'s lines."""
    if word != "yes":
        raise catalog.BadValue("said", "--said quotes the user's yes, and this answer is no",
                               "a no is the user's to give: they answer at their own "
                               "terminal, or the request expires")
    row = _get(request)
    if row is None or row.allow in (None, allow.LISTED):
        raise allow.RequestUnknown(request)
    if row.kind != store.REQUEST_KIND:
        raise SaidNotRequest(row)
    try:
        row, lines = allow.quote(row, said, found=found, api=api, env=env, at=at)
    except allow.NotCounted as exc:
        return not_counted(_get(request) or row, exc)
    if row.allow != allow.ALLOWED or not row.allow_quoted_by or row.allow_words != said:
        raise allow.AlreadyAnswered(row)
    command = command_of(row)
    lines = [*lines, f"request {row.declaration_id}: {allow.state_words(row)}",
             f"now run: {command}"]
    return allow.Said(tuple(lines), {
        "outcome": "answered", "request": row.declaration_id, "allow": row.allow,
        "words": row.allow_words, "pointer": row.allow_reply,
        "quoted_by": row.allow_quoted_by, "quote_check": row.allow_quote_check,
        "command": command})


def not_counted(row: store.Declaration, exc: allow.NotCounted) -> allow.Said:
    """The refusal of a quoted yes to request `row` that can't be counted: why, that the
    request still waits and nothing was recorded, whether to ask again here, the door
    where a reply is still read, and the user's terminal."""
    rid = row.declaration_id
    lines = [f"Not counted: {exc.said}. Request {rid} is still waiting, and nothing was "
             "recorded."]
    if exc.reason in allow.ASK_AGAIN:
        lines.append("Tell them so now, and ask them again here.")
    found = allow.current()
    shown = _approval(row, found, datetime.now(timezone.utc), outcome=REFUSED)
    if shown.replies:
        lines.append(f"They can answer where it was sent: {shown.door}.")
    lines.append(f"At their own terminal: moxi launcher answer {rid} yes")
    if row.allow_module in OWN_COMMAND_MODULES:
        from .api import _shell_command

        try:
            argv = [str(word) for word in json.loads(row.allow_command or "[]")]
        except ValueError:
            argv = []
        if argv:
            lines.append(f"Or there: {_shell_command(argv)}")
    return allow.Said(tuple(lines), {
        "outcome": "not-counted", "request": rid, "reason": exc.said,
        "ask_again": exc.reason in allow.ASK_AGAIN, "door": shown.door},
        exit_code=exits.REFUSED)
