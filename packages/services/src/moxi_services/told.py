"""What the operator is told, and how it reaches them.

A message is recorded, owed, in the same transaction as what it tells of (an approval's
end, a row found running without approval, the watch found off), before anything is
acted on. Only a delivery ends it. Each message's state is `owed`, then `mailed`, then
`heard`; or `joined` to another, which is heard when that one is.

`deliver` runs the order on everything still owed:

1. Joining: when more than one message is owed with no try on record, one transaction
   writes a new message holding their texts, owed, and marks each of them joined to it.
2. Mailing: the text goes as comms mail to the connector identity through comms' teller,
   under services' send-only name (`services`) with no expiry, keyed
   `("approval", <id>, "try-<n>")`. The try number is recorded before the teller is
   called, and moved from `n` to `n + 1` only where `n` is still on record, so no try is
   sent twice. The teller's record decides what follows: `sent`, or a send that may have
   gone (`unknown`), is `mailed`; no record of the number calls the teller again with the
   same key; `trying` asks the teller to try again; ended with nothing posted starts the
   next try, no sooner than an hour after the last one started. There is no last try.
3. The agent that last asked for the row, when it asked under a comms name, gets the same
   text the same way, keyed `("approval-agent", <id>, "try-<n>")`.
4. The ring: for mailed messages, `ring_chat` starts a turn in the operator's chat with
   `RING_WORDS`. One run rings at a time (a lock file in services' state that a second
   run doesn't wait for). An accepted ring makes every mailed message heard; `too-soon`
   is tried again at the wait it names, `failed` after an hour, `off` at each run. There
   is no end date.

Every text ends with `NOT_AN_APPROVAL`, so no text, quoted back, passes
`approvals.phrase_approves`.
"""

from __future__ import annotations

import secrets
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from moxi import files
from moxi.paths import Layout

from . import store
from .rows import MODULE

#: services' send-only comms name, which the alert pass uses too.
SENDER = "services"
#: The head of a message's teller key, and of the agent's copy's.
KEY_HEAD = "approval"
AGENT_HEAD = "approval-agent"
#: The ring's fixed words.
RING_WORDS = "a message about your timers is in your comms mail (check_messages)"
#: How long after a try that ended with nothing posted the next one may start.
NEXT_TRY_S = 3600.0
#: How long after a failed ring the next one is tried.
FAILED_WAIT_S = 3600.0
#: A `too-soon` with no wait named is tried again after this.
TOO_SOON_S = 60.0
#: The ring's lock, in services' state directory.
RING_LOCK = "approvals-ring.lock"
#: The last sentence of every message.
NOT_AN_APPROVAL = "This message is not an approval of anything."
#: Who marks a message heard when a ring is accepted.
BY_RING = "a ring of the operator's chat"

#: Where the operator reads every row with what it runs and when. The texts name it in
#: one place, so another way to read them is added here alone.
LOOK_WITH = "moxi services list"
#: Where the operator reads one row as it stands now.
SHOW_WITH = "moxi services show"
#: The block's line when comms can't reach the operator's chat.
NO_CHAT = ("Moxi can't reach your chat from here. If this changes, you will see it in "
           "moxi doctor.")

OWED, MAILED, HEARD, JOINED = "owed", "mailed", "heard", "joined"
#: The states of a message the operator hasn't heard.
UNHEARD = (OWED, MAILED)


def new_id() -> str:
    """A random message id."""
    return secrets.token_hex(8)


def now() -> float:
    """The time now, from the store's clock (tests set it)."""
    return float(store.clock())


def instant(stamp: str | None) -> float | None:
    from .approvals import instant as read

    return read(stamp)


# --- the texts ---------------------------------------------------------------------------

def _moment(stamp: str | None) -> str:
    from moxi import times

    return times.moment(stamp) if stamp else "an earlier time"


def _indented(lines: Sequence[str]) -> str:
    return "\n".join(f"  {line}" for line in lines)


def approve_way(arg: str) -> str:
    """How the operator approves a row, for a message to them: at their terminal, and on
    the services page when the shell installed here offers it (`page_offered`)."""
    from .approvals import page_offered

    terminal = f"at your own terminal, with `moxi services approve {arg}`"
    return f"{terminal}, or on the services page" if page_offered() else terminal


def code_line(code: str | None, arg: str) -> str:
    """The code's sentence: "Its code is ...", or where to look when there is none. It
    never follows the word approve."""
    if code:
        return f"Its code is {code}."
    return (f"What it runs now can't be read, so it has no code yet; look with "
            f"`{SHOW_WITH} {arg}`.")


def _finish(*parts: str) -> str:
    return "\n".join([*[p for p in parts if p], NOT_AN_APPROVAL])


def _kind(kind: str) -> str:
    return "timer" if kind == "timer" else "daemon"


def within() -> str:
    """How soon after a yes the watch acts, in words: its own interval (`watch.EVERY`)."""
    from .watch import EVERY

    units_of = {"s": "second", "m": "minute", "h": "hour"}
    number, unit = EVERY[:-1], units_of.get(EVERY[-1:])
    if not number.isdigit() or unit is None:
        return EVERY
    return f"{number} {unit}{'' if number == '1' else 's'}"


def ask_end(asks: str, arg: str) -> str:
    """The last lines of a message the launcher sends as its ask, for what it asks
    (`store.ASKS`)."""
    if asks == store.ASK_ON:
        return ("It stays off until you approve the new version. Answer yes to this "
                "message and Moxi turns it on exactly as shown here, within "
                f"{within()} of your answer. If you say no or don't answer, it stays off.")
    if asks == store.ASK_REPLACE:
        return ("The old version keeps running until you approve the new one. Answer yes "
                "to this message and Moxi starts the new version exactly as shown here, "
                f"within {within()} of your answer. If you say no or don't answer, the old "
                "version goes on.")
    return ("Answer yes to this message to approve it as it is. A yes changes nothing "
            "about what runs. If you say no or don't answer, it keeps running without "
            f"your approval. To turn it off: `moxi services disable {arg}`.")


def asks_of(kind: str, *, was_on: bool, held: bool) -> str | None:
    """What a message about a changed row asks (`store.ASKS`), or None: a timer Moxi
    turned off asks to turn this version on, and an adopted daemon whose new version is
    held back to start it in place of the old one. A row that was off already, and a
    daemon whose new version is not held, ask nothing."""
    if kind == "daemon":
        return store.ASK_REPLACE if held else None
    return store.ASK_ON if was_on else None


def changed(ident: str, arg: str, kind: str, *, given: str | None, before: Sequence[str],
            after: Sequence[str], code: str | None, was_on: bool,
            daemon_kept: str | None = None, asks: str | None = None) -> tuple[str, str]:
    """A row the operator approved changed. `was_on` says whether services turned it off
    (else it was off already). `daemon_kept` is said of a daemon whose running process is
    kept: what happens to its new version. With `asks` the text is the launcher's ask of
    it, which ends with `ask_end` in place of the ways and the code."""
    noun = _kind(kind)
    if daemon_kept is not None:
        head = (f"{ident}, a daemon you approved on {_moment(given)}, changed. Its approval "
                f"has ended. {daemon_kept}")
        if asks is not None:
            head = (f"{ident}, a daemon you approved on {_moment(given)}, changed. Its "
                    "approval has ended.")
    elif was_on:
        head = (f"Moxi turned off {ident}, a {noun} you approved on {_moment(given)}, "
                f"because it changed. It stays off until you approve the new version.")
        if asks is not None:
            head = (f"Moxi turned off {ident}, a {noun} you approved on {_moment(given)}, "
                    "because it changed.")
    else:
        head = (f"{ident}, a {noun} you approved on {_moment(given)}, changed while it was "
                f"off already. Its approval has ended, and it stays off until you approve "
                f"the new version.")
    body = ["Before:", _indented(before) if before else "  (not on record)",
            "Now:", _indented(after) if after else "  (it can't be read)"]
    subject = f"{ident} changed and is no longer approved"
    if asks is not None:
        return subject, "\n".join([head, *body, ask_end(asks, arg)])
    return (subject,
            _finish(head, *body, f"You can approve it {approve_way(arg)}.",
                    code_line(code, arg)))


def daemon_kept(backend: str | None, *, held: bool) -> str:
    """What happens to a changed daemon's new version, as the message says it."""
    if not held:
        return ("The version you approved still runs; its new version does not start "
                "until you approve it.")
    if backend == "launchd":
        return ("The version you approved still runs, and its new version is held back "
                "until you approve it. If the running process ends, launchd starts the "
                "version you approved again, until your next login.")
    return ("The version you approved still runs, and its new version is held back until "
            "you approve it. If the running process ends, the daemon stays off until "
            "then.")


def off_outside(ident: str, arg: str, kind: str, *, given: str | None) -> tuple[str, str]:
    """A row the operator approved was turned off, and not by them, an agent's pause or
    Moxi."""
    return (f"{ident} was turned off outside Moxi",
            _finish(f"{ident}, a {_kind(kind)} you approved on {_moment(given)}, was turned "
                    "off, and Moxi did not do it. Its approval has ended.",
                    f"To turn it on again, run `moxi services enable {arg}` at your own "
                    "terminal."))


def unapproved(ident: str, arg: str, kind: str, *, block: Sequence[str],
               code: str | None, ended: bool = False,
               ask: bool = False) -> tuple[str, str]:
    """A row found running, or registered while running, that the operator never
    approved, or whose last approval has `ended`. With `ask` the text is the launcher's
    ask to approve it as it is."""
    why = ("its approval has ended, so it runs without one" if ended
           else "you never approved it")
    if ask:
        return (f"{ident} is running without approval",
                "\n".join([f"{ident} is running and {why}. It runs:", _indented(block),
                           "Moxi left it running.", ask_end(store.ASK_APPROVE, arg)]))
    return (f"{ident} is running without approval",
            _finish(f"{ident} is running and {why}. It runs:",
                    _indented(block),
                    "Moxi left it running. You can approve it "
                    f"{approve_way(arg)}, or turn it off with "
                    f"`moxi services disable {arg}`.",
                    code_line(code, arg)))


def still_off(ident: str, why: Sequence[str]) -> tuple[str, str]:
    """The operator's yes to the watch's message is recorded, and turning the row on
    failed."""
    said = [line for line in why if line] or ["the supervisor gave no reason"]
    return (f"{ident} is approved and still off",
            _finish(f"Your approval of {ident} is recorded, but turning it on failed, so it "
                    "is still off:", _indented(said)))


def with_line(text: str, line: str) -> str:
    """`text` with `line` before its last sentence (`NOT_AN_APPROVAL`)."""
    lines = text.split("\n")
    if lines and lines[-1] == NOT_AN_APPROVAL:
        return "\n".join([*lines[:-1], line, NOT_AN_APPROVAL])
    return "\n".join([*lines, line])


def removed(ident: str, kind: str, *, given: str | None, block: Sequence[str],
            by: str) -> tuple[str, str]:
    """A row the operator approved was removed by a run that isn't theirs."""
    return (f"{ident} was removed",
            _finish(f"{ident}, a {_kind(kind)} you approved on {_moment(given)}, was "
                    f"removed by {by}. It ran:", _indented(block),
                    "Nothing of it runs now; it was not your own removal."))


def found(rows_on: int, units_found: int) -> tuple[str, str]:
    """Everything found running without approval at once: how many, and where each is
    listed."""
    parts = []
    if rows_on:
        parts.append(f"{rows_on} timer{'s' if rows_on != 1 else ''} or "
                     f"daemon{'s' if rows_on != 1 else ''} of moxi services")
    if units_found:
        parts.append(f"{units_found} timer{'s' if units_found != 1 else ''} that no row of "
                     "moxi services holds")
    what = " and ".join(parts)
    return (f"{what} {'is' if rows_on + units_found == 1 else 'are'} running without "
            "approval",
            _finish(f"Moxi found {what} running without your approval. Moxi left "
                    f"{'it' if rows_on + units_found == 1 else 'them'} running.",
                    f"`{LOOK_WITH}` lists each one with what it runs and when. You can "
                    "approve each one at your own terminal with `moxi services approve "
                    "NAME`, or turn it off with `moxi services disable NAME`.",
                    _page_line(rows_on)))


def _page_line(rows_on: int) -> str:
    """The line that names the services page in `found`, for rows of moxi services only:
    a timer no row holds isn't on the page. Empty when the page isn't offered here."""
    from .approvals import page_offered

    if not rows_on or not page_offered():
        return ""
    return ("A timer or daemon of moxi services can also be approved on the services "
            "page.")


def watch_back(ident: str, *, since: str | None, missing: bool) -> tuple[str, str]:
    """The approval watch was off or missing while something was approved."""
    how = "missing" if missing else "off"
    return (f"the approval watch was {how}",
            _finish(f"The approval watch, {ident}, was {how}, so nothing was checked "
                    f"since {_moment(since)}. It is back on now."))


def _clock(at: float | None) -> str:
    from moxi import times

    return times.moment(at) if at is not None else "an earlier time"


def pause_ran_out(ident: str, *, who: str, made: float | None, until: float | None,
                  why: str) -> tuple[str, str]:
    """An agent's timed pause of a timer ran out before its maker ended it: an update
    may have died, or taken longer than it said."""
    return (f"the pause of {ident} ran out",
            _finish(f"{who} paused {ident} at {_clock(made)} until {_clock(until)} "
                    f"({why or 'no reason given'}), and the pause ran out before it was "
                    f"ended, so its runs have gone on since {_clock(until)}.",
                    "That can mean that an update died or took longer than it said. "
                    f"`{SHOW_WITH} {ident}` shows how its runs go now."))


def pause_kept(ident: str, *, who: str, why: str) -> tuple[str, str]:
    """An agent paused a timer with no end (`--keep`)."""
    return (f"{ident} is kept off",
            _finish(f"{who} paused {ident} with no end: {why or 'no reason given'}. Its "
                    "runs are skipped until the pause is ended, with `moxi services "
                    f"resume --kept {ident}`."))


def joined(texts: Sequence[str]) -> tuple[str, str]:
    """Several messages in one."""
    body = []
    for n, text in enumerate(texts):
        lines = [line for line in text.split("\n") if line != NOT_AN_APPROVAL]
        if n:
            body.append("")
        body += lines
    return f"{len(texts)} things happened to timers and daemons", _finish(*body)


# --- the record --------------------------------------------------------------------------

def agent_of(conn, row: str) -> str | None:
    """The comms name of the agent that last asked for row `row`, or None: the last
    request recorded by a caller (not services' own) is read, and only an asker under a
    comms name counts. A request recorded before the asker's kind was kept counts for
    none."""
    for request in reversed(store.ledger_of(conn).requests):
        if request.row != row or request.asker == store.ASKER_SERVICES:
            continue
        return request.asked_by if request.asker == store.ASKER_COMMS else None
    return None


def owe(conn, subject: str, text: str, about: Sequence[str], *,
        agent: str | None = None, asks: tuple[str, str, str] | None = None) -> str:
    """Record a message, owed, in the caller's transaction. `asks` is what it asks, the
    id of the request it was written with and the launcher's words for that ask.
    Returns its id."""
    ident = new_id()
    store.insert_message(conn, ident=ident, subject=subject, text=text,
                         about=list(about), agent=agent, asks=asks)
    return ident


def unheard(where: str | None = None) -> list[store.Message]:
    """The messages the operator hasn't heard, oldest first: those owed or mailed."""
    return [m for m in store.read_messages(where) if m.state in UNHEARD]


def mark_heard(ident: str, *, by: str) -> bool:
    """Mark message `ident` heard, and every message joined to it; whether it was one
    not heard yet."""
    def change(conn):
        found = {m.id: m for m in store.messages_of(conn)}
        message = found.get(ident)
        if message is None or message.state not in UNHEARD:
            return False
        _heard(conn, [ident], found, by=by)
        return True
    return store.write(change)


def _heard(conn, idents: Sequence[str], found: dict, *, by: str) -> None:
    at = store.now()
    for ident in idents:
        store.set_message(conn, ident, state=HEARD, heard=at, heard_by=by)
        for child in found.values():
            if child.joined_to == ident and child.heard is None:
                store.set_message(conn, child.id, heard=at, heard_by=by)


# --- delivery ----------------------------------------------------------------------------

#: `deliver`'s default for `comms`: load comms' API.
LOAD = object()


@dataclass
class Delivered:
    """What one delivery did: messages mailed, agent copies told, the ring's answer, and
    what it said."""

    mailed: list[str] = field(default_factory=list)
    copies: list[str] = field(default_factory=list)
    ring: str | None = None
    said: list[str] = field(default_factory=list)


def key(ident: str, n: int, *, head: str = KEY_HEAD) -> tuple[str, str, str]:
    """A message's teller key for try `n`."""
    return (head, ident, f"try-{n}")


def ring_lock_path() -> Path:
    return Layout(MODULE).state_dir() / RING_LOCK


def _comms():
    from . import alerts

    try:
        return alerts.comms_api()
    except Exception:  # noqa: BLE001 - a comms that won't load is no comms
        return None


def _identity() -> str | None:
    from . import awake

    try:
        found = awake.connector_identity()
    except Exception:  # noqa: BLE001 - an identity that can't be read is none
        return None
    return found or None


def inside_session() -> bool:
    """Whether this run is inside an agent's session (`moxi.terminal.agent`), where comms
    refuses every send under a send-only name. A test that fails says no, and comms
    decides."""
    import moxi.terminal

    try:
        return moxi.terminal.agent() is not None
    except Exception:  # noqa: BLE001 - comms refuses what it can't place
        return False


#: The line a delivery inside a session says.
INSIDE = ("services: a run inside a session sends nothing, so what is owed stays owed "
          "for the next run outside every session")


def deliver(*, comms=LOAD, identity: Callable[[], str | None] | None = None,
            ring: bool = True, launcher=LOAD) -> Delivered:
    """Deliver what is owed (the order in the module doc). Never raises for a delivery
    that failed: what didn't go stays owed for the next run. Takes no lock but the ring's,
    which it doesn't wait for, and the asking's (`asking.ask_messages`). A run inside a
    session sends nothing and counts no try."""
    from . import asking

    done = Delivered()
    try:
        if not store.is_told_store_at():
            return done
        if inside_session():
            done.said.append(INSIDE)
            return done
        _join()
        held = asking.ask_messages(done.said,
                                   api=... if launcher is LOAD else launcher)
        api = _comms() if comms is LOAD else comms
        if api is None:
            done.said.append("comms is not available, so what is owed stays owed")
            return done
        messages = store.read_messages()
        owed = [m for m in messages if m.state == OWED]
        if owed:
            who = _identity() if identity is None else identity()
            if who is None:
                done.said.append("comms' connector identity can't be read, so what is "
                                 "owed stays owed")
            else:
                for message in owed:
                    if message.id in held:
                        continue
                    if _try(api, message, to=who, head=KEY_HEAD, agent=False):
                        _set_if(message.id, OWED, state=MAILED, mailed=store.now())
                        done.mailed.append(message.id)
        for message in store.read_messages():
            if message.agent and message.agent_done is None:
                if _try(api, message, to=message.agent, head=AGENT_HEAD, agent=True):
                    store.write(lambda c, i=message.id: store.set_message(
                        c, i, agent_done=store.now()))
                    done.copies.append(message.id)
        if ring:
            done.ring = _ring(api)
    except Exception as exc:  # noqa: BLE001 - a delivery never fails its caller
        done.said.append(f"what is owed was not delivered: {exc}")
    return done


def _join() -> None:
    def change(conn):
        # A message whose ask was tried is decided, and is never joined.
        owed = [m for m in store.messages_of(conn)
                if m.state == OWED and m.try_n is None and m.ask_state is None]
        if len(owed) < 2:
            return
        subject, text = joined([m.text for m in owed])
        about = sorted({a for m in owed for a in m.about()})
        agents = {m.agent for m in owed}
        parent = owe(conn, subject, text, about,
                     agent=agents.pop() if len(agents) == 1 else None)
        for m in owed:
            if m.asks is not None:
                store.set_message(conn, m.id, ask_state=store.ASK_MAIL)
            store.set_message(conn, m.id, state=JOINED, joined_to=parent,
                              # A child's own copy to its agent is left to go.
                              agent=m.agent if len(agents) != 1 or m.agent is None
                              else None)
    store.write(change)


def _set_if(ident: str, was: str, **fields) -> None:
    def change(conn):
        found = next((m for m in store.messages_of(conn) if m.id == ident), None)
        if found is not None and found.state == was:
            store.set_message(conn, ident, **fields)
    store.write(change)


def _claim(ident: str, *, was: int | None, to: int, agent: bool) -> bool:
    """Move a message's try from `was` to `to`, only where `was` is still on record."""
    col, stamp_col = ("agent_try", "agent_tried") if agent else ("try", "tried")

    def change(conn):
        return conn.execute(f'UPDATE messages SET "{col}" = ?, "{stamp_col}" = ? '
                            f'WHERE id = ? AND "{col}" IS ?',
                            (to, store.now(), ident, was)).rowcount > 0
    return store.write(change)


def _last(api, k) -> object | None:
    try:
        found = api.told_records(SENDER, key=k)
    except (OSError, ValueError):
        return None
    return found[-1] if found else None


def _went(told) -> bool:
    """`sent`, or a send that may have gone (`unknown`)."""
    if told is None:
        return False
    return told.state == "sent" or any(
        send.state == "unknown" for send in getattr(told, "sends", ()))


def _tell(api, message: store.Message, k, to: str) -> object | None:
    from moxi import files as core_files

    try:
        return api.tell(MODULE, SENDER, key=k, to=(to,), text=message.text,
                        heads_up=message.subject)
    except (OSError, ValueError, core_files.LockTimeout):
        return None


def _try(api, message: store.Message, *, to: str, head: str, agent: bool) -> bool:
    """One step of a message's mail (or its agent's copy); whether it has gone."""
    from .alerts import ended_undelivered

    n = message.agent_try if agent else message.try_n
    tried = message.agent_tried if agent else message.tried
    if n is None:
        if not _claim(message.id, was=None, to=1, agent=agent):
            return False
        return _went(_tell(api, message, key(message.id, 1, head=head), to))
    k = key(message.id, n, head=head)
    told = _last(api, k)
    if told is None:
        return _went(_tell(api, message, k, to))
    if _went(told):
        return True
    if told.state == "trying":
        try:
            api.retry_told(MODULE, prefix=(head, message.id))
        except (OSError, ValueError):
            pass
        return False
    if ended_undelivered(told):
        last = instant(tried)
        if last is not None and now() - last < NEXT_TRY_S:
            return False
        if not _claim(message.id, was=n, to=n + 1, agent=agent):
            return False
        return _went(_tell(api, message, key(message.id, n + 1, head=head), to))
    return False


def _ring(api) -> str | None:
    """Ring for the mailed messages, unless another run rings now or the last answer
    named a later time; the answer's state, or None when no ring was made."""
    if not callable(getattr(api, "ring_chat", None)):
        return None
    try:
        with files.lock(ring_lock_path(), timeout_s=0):
            return _ring_locked(api)
    except files.LockTimeout:
        return None


def _ring_locked(api) -> str | None:
    messages = store.read_messages()
    mailed = [m.id for m in messages if m.state == MAILED]
    if not mailed:
        return None
    last = store.read_ring()
    if last is not None and last.next_at is not None:
        due = instant(last.next_at)
        if due is not None and now() < due:
            return None
    try:
        answer = api.ring_chat(by=SENDER, what=RING_WORDS)
        state = str(getattr(answer, "state", "failed"))
        wait = getattr(answer, "wait_s", None)
        why = getattr(answer, "why", None)
    except Exception as exc:  # noqa: BLE001 - a ring that raised failed
        state, wait, why = "failed", None, str(exc)
    at = now()
    next_at = None
    if state == "too-soon":
        next_at = at + (float(wait) if isinstance(wait, (int, float)) else TOO_SOON_S)
    elif state not in ("rung", "off"):
        next_at = at + FAILED_WAIT_S

    def change(conn):
        store.set_ring(conn, store.Ring(state, store.stamp(at),
                                        None if why is None else str(why),
                                        None if next_at is None else store.stamp(next_at)))
        if state == "rung":
            found = {m.id: m for m in store.messages_of(conn)}
            _heard(conn, [i for i in mailed if found.get(i) and found[i].state == MAILED],
                   found, by=BY_RING)
    store.write(change)
    return state


def about_json(message: store.Message) -> dict:
    """A message for `--json` and the page."""
    return {"id": message.id, "subject": message.subject, "text": message.text,
            "state": message.state, "made": message.made, "mailed": message.mailed,
            "heard": message.heard, "about": message.about()}


__all__ = [
    # keep-sorted start
    "AGENT_HEAD",
    "BY_RING",
    "Delivered",
    "FAILED_WAIT_S",
    "HEARD",
    "INSIDE",
    "JOINED",
    "KEY_HEAD",
    "LOAD",
    "LOOK_WITH",
    "MAILED",
    "NEXT_TRY_S",
    "NOT_AN_APPROVAL",
    "NO_CHAT",
    "OWED",
    "RING_LOCK",
    "RING_WORDS",
    "SENDER",
    "SHOW_WITH",
    "TOO_SOON_S",
    "UNHEARD",
    "about_json",
    "agent_of",
    "approve_way",
    "ask_end",
    "asks_of",
    "changed",
    "code_line",
    "daemon_kept",
    "deliver",
    "found",
    "inside_session",
    "joined",
    "key",
    "mark_heard",
    "new_id",
    "now",
    "off_outside",
    "owe",
    "pause_kept",
    "pause_ran_out",
    "removed",
    "ring_lock_path",
    "still_off",
    "unapproved",
    "unheard",
    "watch_back",
    "with_line",
    "within",
    # keep-sorted end
]
