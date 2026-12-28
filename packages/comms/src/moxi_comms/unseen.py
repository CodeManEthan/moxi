"""Messages sent into a terminal that hasn't shown them, and mail a terminal hasn't taken.

Some sessions take a message straight into the terminal a person has open, through a
tool that may take a text and never show it, or show it much later. Their adapter binds
with `asks: true` and asks the daemon before each step (`hand_next`, `hand_report`): the
daemon holds the state, in comms.db's `hands` (`store.books`), and the adapter keeps
none. Once sent, a message is never sent again by itself.

This module holds what the daemon does around that state and what reads it from
outside:

  * `Watch`, the daemon's timer: one notice, through comms' teller under
    `comms-notices`, for a hand open `NOTICE_AFTER_S` and for mail a session that asks
    hasn't taken in that time, to the message's sender and the operator's connector
    (`[connector] identity`), or the queue owner when there is no connector; about one
    of these notices itself, to the connector alone, so that no two sessions that can't
    take a text go on telling each other;
  * the texts of those notices, and who gets them;
  * `listed`, every open hand read from the store, which works with the daemon down;
  * `doctor_rows`, a row for each open hand whose notice reached nobody.

A notice counts as told only when its send went. One whose send didn't go is tried again,
at most once every `TICK_S`, until it goes or the teller ends it for good; ended, it
reached nobody.

The choice a person or the sender makes (send it again, or let it go) is the daemon's
`unseen` method, which `moxi comms unseen` calls.
"""

from __future__ import annotations

import calendar
import logging
import threading
import time
from dataclasses import dataclass

from moxi import times

from . import config, teller
from .store import books as books_mod

log = logging.getLogger("comms.unseen")

MODULE = "comms"
#: The send-only name the notices go under (module.py reserves it for comms).
SENDER = "comms-notices"
#: The teller keys' first segments: `unseen` and the hand's number; `unsent`, the
#: message and its recipient.
KEY_UNSEEN = "unseen"
KEY_UNSENT = "unsent"
#: How long a hand stays open, or mail waits for a session that asks, before its notice.
NOTICE_AFTER_S = 5 * 60.0
#: Nothing is told this long after the daemon's start or the name's bind, so a sighting
#: comes first.
QUIET_S = 60.0
#: How long, at most, a due notice waits for the session's next question (a `not-yet`
#: for an open hand of a bound launch, a `hand_next` for mail), from when the daemon
#: first saw it due.
LOOK_WAIT_S = 60.0
#: How long an answer that a turn runs keeps an unsent notice back.
TURN_RUNS_S = 60.0
#: The one `code` of `hand_next` the daemon acts on: a turn runs, so the send's own words
#: say why the mail waits, and its unsent notice is not told now.
TURN_RUNS = "turn-runs"
#: The longest wait of the timer while a session asks or a hand is open.
TICK_S = 60.0
#: What one try of a notice came to (`tell`): its send went; it ended for good without
#: going, as far as comms knows; or it is still to be sent, by a later pass.
WENT = "went"
ENDED = "ended"
PENDING = "pending"
#: The `hand_report` states.
SHOWN = "shown"
REFUSED = books_mod.REFUSED
NEVER_HAD_IT = books_mod.NEVER_HAD_IT
NOT_YET = "not-yet"
REPORTS = (SHOWN, REFUSED, NEVER_HAD_IT, NOT_YET)
#: The choices, as `moxi comms unseen` names them and the `unseen` method takes them.
SEND_AGAIN = books_mod.SENT_AGAIN
LET_GO = books_mod.LET_GO
CHOICES = (SEND_AGAIN, LET_GO)
#: The reason an unsent notice gives when nothing else says why.
NOT_ASKED = "its session hasn't asked for it"
STUCK = "its session is marked stuck"
COLD = "its cache has gone cold"
#: The doctor record of unsent mail whose notice could reach nobody.
NOBODY_RECORD = "unsent-told-nobody"

#: How a terminal's tool is spelled in a notice, by the harness its adapter kind names.
_TOOLS = {"claude": "Claude", "codex": "Codex", "opencode": "OpenCode", "pi": "Pi",
          "grok": "Grok", "copilot": "Copilot", "muse": "Muse",
          "antigravity": "Antigravity"}


def epoch(stamp: str | None) -> float | None:
    """A store stamp (`%Y-%m-%dT%H:%M:%SZ`, UTC) as epoch seconds, or None."""
    if not stamp:
        return None
    try:
        return float(calendar.timegm(time.strptime(stamp, books_mod.TIMESTAMP_FMT)))
    except (TypeError, ValueError):
        return None


def tool_name(adapter: str, kinds=None) -> str:
    """The tool behind an adapter kind, as a notice names it: `Grok` for `grok`."""
    kind = kinds.get(adapter) if kinds is not None else None
    harness = getattr(kind, "harness", None) or adapter
    return _TOOLS.get(harness, harness[:1].upper() + harness[1:])


def view(hand) -> dict:
    """One hand as the daemon's answers carry it."""
    return {"hand": hand.id, "message_id": hand.message_id, "recipient": hand.name,
            "state": hand.state, "adapter": hand.adapter, "queued_at": hand.queued_at,
            "sent_at": hand.sent_at, "told_at": hand.told_at,
            "told_to": (hand.told_to or "").split(),
            "ended_at": hand.ended_at, "ended_by": hand.ended_by,
            "refused": hand.refused, "withdrawn_at": hand.withdrawn_at}


def told_words(hand: dict) -> str:
    """Whether the notice of `hand` (a `view`) was told, as a list's line ends with it:
    empty while it hasn't been."""
    if hand.get("told_at") is None:
        return ""
    if not hand.get("told_to"):
        return "; no notice of it is known to have reached anyone"
    return f"; told {times.moment(hand['told_at'])}"


def _later(count: int) -> str:
    if count <= 0:
        return ""
    noun = "message waits" if count == 1 else "messages wait"
    return f" {count} later {noun} behind it."


def unseen_text(*, message_id: str, sender: str | None, recipient: str, tool: str,
                sent_at: str, behind: int | None, session: str, now: float) -> str:
    """The notice of a hand open `NOTICE_AFTER_S`. `session` is `bound`, `ended` (its
    claim's end is proved) or `gone` (only its connection is). `behind` counts the
    recipient's rows, left out at 0 and when the launch isn't bound (None)."""
    source = f" from {sender}" if sender else ""
    when = times.near(sent_at, now=now)
    head = f"Message {message_id}{source} to {recipient} was handed to its {tool} terminal at {when}"
    if session == "ended":
        head += " and hasn't shown there. Its session has ended."
    elif session == "gone":
        head += ("; its session isn't connected, so Moxi can't see whether it showed.")
    else:
        head += " and hasn't shown there."
    return (head + _later(behind or 0)
            + " It won't be sent again by itself. To send it again: "
            f"`moxi comms unseen --send-again {message_id} {recipient} --as NAME`. If it "
            "is only late, it then shows twice. To let it go, so that the others move: "
            f"`moxi comms unseen --let-go {message_id} {recipient} --as NAME`.")


def unsent_text(*, message_id: str, sender: str | None, recipient: str, tool: str,
                queued_at: str, reason: str, now: float) -> str:
    """The notice of mail a session that asks hasn't taken in `NOTICE_AFTER_S`."""
    source = f" from {sender}" if sender else ""
    when = times.near(queued_at, now=now)
    return (f"Message {message_id}{source} to {recipient} has waited since {when} and "
            f"hasn't been sent into its {tool} terminal: {reason}. It goes in by itself "
            "once the terminal can take it; nothing needs choosing.")


# --------------------------------------------------------------------------- who is told

@dataclass(frozen=True)
class Source:
    """What a notice needs of its message: its sender's qualified name (None when it has
    no one to tell: a module's name, the operator's, an `agent-N` that ended, or the
    notices' own name), the name to show, whether its line zero held it at the
    send (`[held]`, or a cache cold then), and whether it is a notice from
    `comms-notices` itself."""

    sender: str | None
    shown_as: str | None
    held_at_send: bool
    is_notice: bool = False


def source_of(daemon, message_id: str, recipient: str) -> Source:
    """The sender of `message_id` as a notice to `recipient`'s side reads it."""
    from .machine_line import COLD_AT_LIVE, parse
    from .record import AUTHOR_IDENTITY
    from .scoping import is_auto_name, split_tag

    try:
        msg = daemon.record.get_message(message_id)
    except Exception:                                          # noqa: BLE001
        log.exception("unseen: could not read message %s", message_id)
        msg = None
    if msg is None:
        return Source(None, None, held_at_send=False)
    try:
        shown = daemon.attribute(msg).qualified
    except Exception:                                          # noqa: BLE001
        shown = str(msg.author_id)
    sender = shown if msg.author_kind == AUTHOR_IDENTITY else None
    if sender is not None:
        name = split_tag(sender)[0]
        with daemon._lock:
            bound = sender in daemon.bindings
        if sender == SENDER or (is_auto_name(name) and not bound):
            sender = None
    if shown == SENDER:
        sender = None
    ml = parse(msg.content)
    held = False
    if ml is not None:
        held = bool(ml.held)
        position = next((i for i, tag in enumerate(ml.recipients)
                         if _names(daemon, tag, recipient)), None)
        sent = epoch(msg.timestamp)
        if (not held and ml.cold_at and position is not None
                and position < len(ml.cold_at) and sent is not None):
            value = ml.cold_at[position]
            held = value != COLD_AT_LIVE and isinstance(value, int) and value <= sent
    return Source(sender, shown, held_at_send=held, is_notice=shown == SENDER)


def _names(daemon, tag: str, recipient: str) -> bool:
    try:
        r = daemon.resolve(tag)
    except Exception:                                          # noqa: BLE001
        return False
    return r.resolvable and r.qualified == recipient


def connector_of(daemon) -> str | None:
    """The operator's connector, `[connector] identity`, when it is there: bound now, or
    a standing name in comms.db. The setting has a default, so the name alone proves
    nothing."""
    from . import directory
    from .scoping import GLOBAL

    try:
        name = config.load(daemon.books.env).connector.identity
    except config.ConfigError:
        return None
    if not name:
        return None
    with daemon._lock:
        if name in daemon.bindings:
            return name
    try:
        with daemon._db() as db:
            return name if directory.standing_row(db, name, GLOBAL) is not None else None
    except Exception:                                          # noqa: BLE001
        return None


def queue_owner_of(daemon) -> str | None:
    try:
        return config.load(daemon.books.env).policy.queue_owner or None
    except config.ConfigError:
        return None


def told_to(daemon, recipient: str, source: Source, *,
            sender_only: bool = False) -> list[str]:
    """Whom a notice about mail to `recipient` goes to: the sender, and the connector,
    or the queue owner when there is no connector (or the connector is `recipient`);
    with `sender_only`, the sender alone. Mail that is itself such a notice never goes on
    to the queue owner: with no connector, or to the connector, it reaches nobody. Each
    once, and never `recipient` itself."""
    names = [source.sender]
    if not sender_only:
        told = [connector_of(daemon)]
        if not source.is_notice:
            told.append(queue_owner_of(daemon))
        names.append(next((name for name in told if name and name != recipient), None))
    out = []
    for name in names:
        if name and name != recipient and name not in out:
            out.append(name)
    return out


def tell(key: tuple, to: list[str], text: str, fields: dict) -> tuple[str, list[str]]:
    """One notice under `comms-notices`, once per `key`; a send still `trying` is tried
    again, as the expiry notices' are. What it came to (`WENT`, `ENDED` or `PENDING`,
    which a teller that raised is too) and the names it went to: the teller keeps those of
    the key's first try."""
    try:
        told = teller.tell(MODULE, SENDER, key, list(to), text, expires="never",
                           interrupt=False, fields=fields)
        if told.already_told and told.state == "trying":
            retried = teller.retry_told(MODULE, prefix=key)
            if retried:
                told = retried[0]
    except Exception:                                          # noqa: BLE001
        log.exception("unseen: telling %s failed; a later pass tries again", key)
        return PENDING, []
    if told.state == "trying":
        return PENDING, []
    if told.state == "sent":
        return WENT, [name for send in told.sends for name in send.to] or list(to)
    log.warning("unseen: the notice %s ended without a send that went: %s", key,
                told.why or told.state)
    return ENDED, []


# --------------------------------------------------------------------------- the timer

@dataclass(frozen=True)
class Asked:
    """A session's last `hand_next`, by the daemon's clock."""

    at: float
    can: bool
    code: str | None


class Watch:
    """The daemon's timer for both notices, beside its expiry loop: woken by a change and
    otherwise at least once a minute while a session asks or a hand is open, and asleep
    when neither. It never holds the daemon's lock while it tells. What it keeps is
    memory: what each session last said, the reasons its tool gave, and when it first
    saw a notice due; what has been told is the teller's and the `hands` row's."""

    def __init__(self, daemon):
        self.daemon = daemon
        self._cond = threading.Condition()
        self._pass = threading.Lock()
        self._woken = False
        #: qualified -> the session's last `hand_next`.
        self.asked_at: dict[str, Asked] = {}
        #: qualified -> (the reason its tool can't take a text, when it said so).
        self.reasons: dict[str, tuple[str, float]] = {}
        #: hand number -> when its session last reported it `not-yet`.
        self.looks: dict[int, float] = {}
        #: a notice's key -> when the daemon first saw it due.
        self.first_due: dict[tuple, float] = {}
        #: a notice's key -> when a send of it that didn't go may be tried again.
        self.again_at: dict[tuple, float] = {}
        #: the (message, recipient) pairs whose unsent notice was told, or reached nobody.
        self.told_unsent: set[tuple[str, str]] = set()
        self._nobody: set[tuple[str, str]] = set()
        #: (message, recipient) -> its `Source`, for the rows a session that asks holds.
        self._sources: dict[tuple[str, str], Source] = {}
        self._nobody_said: frozenset = frozenset()

    # -- what the daemon tells it ---------------------------------------------------------
    def asked(self, qualified: str, *, can: bool, code: str | None,
              reason: str | None) -> None:
        now = self.daemon.clock()
        with self._cond:
            self.asked_at[qualified] = Asked(at=now, can=can, code=code)
            if can:
                self.reasons.pop(qualified, None)
            elif reason:
                self.reasons[qualified] = (reason, now)
        self.wake()

    def looked(self, hand_id: int) -> None:
        with self._cond:
            self.looks[int(hand_id)] = self.daemon.clock()
        self.wake()

    def seen(self, qualified: str, message_id: str) -> None:
        """A hand of the message was seen: what was kept for its mail is done with."""
        with self._cond:
            self.told_unsent.discard((message_id, qualified))
            self.first_due.pop((KEY_UNSENT, message_id, qualified), None)
            self.reasons.pop(qualified, None)

    def wake(self) -> None:
        with self._cond:
            self._woken = True
            self._cond.notify_all()

    def reason_for(self, qualified: str, message_id: str | None) -> str | None:
        """Why mail to `qualified` waits, in its session's words: the newer of the
        reason its tool gives for not taking a text, gone once it says it can, and the
        reason it gave for refusing `message_id`, kept until a hand of it is seen. None
        when it gave none."""
        with self._cond:
            held = self.reasons.get(qualified)
        refused = None
        if message_id is not None and self.daemon.books.is_open:
            try:
                refused = self.daemon.books.refused_reason(qualified, message_id)
            except Exception:                                  # noqa: BLE001
                refused = None
        if refused is not None:
            at = epoch(refused[1]) or 0.0
            if held is None or at >= held[1]:
                return refused[0]
        return None if held is None else held[0]

    # -- the loop ---------------------------------------------------------------------------
    def run(self) -> None:
        daemon = self.daemon
        while not daemon._stop.is_set():
            try:
                wait = self.check()
            except Exception:                                  # noqa: BLE001
                log.exception("unseen: a pass failed; the next one tries again")
                wait = TICK_S
            with self._cond:
                if not self._woken and not daemon._stop.is_set():
                    self._cond.wait(None if wait is None else max(0.01, min(wait, TICK_S)))
                self._woken = False

    def check(self) -> float | None:
        """One pass: every due notice that may go now is told. Returns how long until
        the next may be due (by the daemon's clock), or None when no session asks and no
        hand is open."""
        with self._pass:
            return self._check()

    def _check(self) -> float | None:
        d = self.daemon
        if not d.books.is_open:
            return None
        now = d.clock()
        hands = d.books.open_hands()
        with d._lock:
            bound = {q: b for q, b in d.bindings.items()}
        asking = {q: b for q, b in bound.items() if getattr(b, "asks", False)}
        if not hands and not asking:
            self._say_nobody()
            return None
        nexts: list[float] = []
        for hand in hands:
            when = self._hand(hand, bound.get(hand.name), now)
            if when is not None:
                nexts.append(when)
        by_launch = {(h.name, h.launch): h for h in hands}
        live = set()
        for q, b in asking.items():
            for row in d.books.rows(q):
                live.add((row.message_id, q))
                when = self._unsent(row, b, by_launch.get((q, b.claim_key)), now)
                if when is not None:
                    nexts.append(when)
        with self._cond:
            self._nobody &= live
            keys = {(KEY_UNSEEN, str(hand.id)) for hand in hands}
            keys |= {(KEY_UNSENT, *pair) for pair in live}
            self.again_at = {key: at for key, at in self.again_at.items() if key in keys}
            self._sources = {pair: kept for pair, kept in self._sources.items()
                             if pair in live}
        self._say_nobody()
        return max(0.0, min(nexts) - now) if nexts else TICK_S

    def _quiet_until(self, b) -> float:
        d = self.daemon
        until = d.started_at + QUIET_S
        if b is not None:
            until = max(until, b.bound_at + QUIET_S)
        return until

    def _hand(self, hand, b, now: float) -> float | None:
        """The notice of one open hand: told when it is due, or when it may be next."""
        if hand.told_at is not None:
            return None
        sent = epoch(hand.sent_at)
        if sent is None:
            return None
        due = sent + NOTICE_AFTER_S
        if now < due:
            return due
        quiet = self._quiet_until(b)
        if now < quiet:
            return quiet
        key = (KEY_UNSEEN, str(hand.id))
        with self._cond:
            first = self.first_due.setdefault(key, now)
            look = self.looks.get(hand.id)
            again = self.again_at.get(key, now)
        if now < again:
            return again
        launch_bound = b is not None and b.claim_key == hand.launch
        if launch_bound and (look is None or look < due) and now < first + LOOK_WAIT_S:
            return first + LOOK_WAIT_S
        if not self._tell_hand(hand, b if launch_bound else None, now):
            return self._try_later(key, now)
        with self._cond:
            self.first_due.pop(key, None)
        return None

    def _try_later(self, key: tuple, now: float) -> float:
        """The notice `key` hasn't gone: when a pass may try it again."""
        with self._cond:
            self.again_at[key] = now + TICK_S
        return now + TICK_S

    def _tell_hand(self, hand, b, now: float) -> bool:
        """Tell the notice of one open hand, and note on it whom it reached, once it
        went or can reach nobody. False when it is still to be sent."""
        from .mcp.tokens import claim_ended

        d = self.daemon
        source = source_of(d, hand.message_id, hand.name)
        to = told_to(d, hand.name, source)
        if b is not None:
            session = "bound"
            try:
                behind = len(d.books.rows(hand.name))
            except Exception:                                  # noqa: BLE001
                behind = None
        else:
            session = "ended" if claim_ended(hand.launch) else "gone"
            behind = None
        text = unseen_text(message_id=hand.message_id, sender=source.shown_as,
                           recipient=hand.name, tool=tool_name(hand.adapter, d.kinds),
                           sent_at=hand.sent_at, behind=behind, session=session, now=now)
        if to:
            came_to, to = tell((KEY_UNSEEN, str(hand.id)), to, text,
                               {"message_id": hand.message_id, "recipient": hand.name,
                                "hand": hand.id})
            if came_to == PENDING:
                return False
        if not to:
            log.warning("unseen: hand %s of message %s to %s hasn't shown, and nobody can "
                        "be told; moxi doctor lists it", hand.id, hand.message_id,
                        hand.name)
        d.books.note_told(hand.id, to)
        return True

    def _unsent(self, row, b, hand, now: float) -> float | None:
        """The notice of one row of a session that asks: told when it is due and may go,
        or when it may be next. `hand` is the open hand of `b`'s launch, if any: the row
        waits behind it."""
        d = self.daemon
        q, mid = row.name, row.message_id
        pair = (mid, q)
        with self._cond:
            if pair in self.told_unsent:
                return None
        queued = epoch(row.queued_at)
        if queued is None:
            return None
        due = queued + NOTICE_AFTER_S
        if now < due:
            return due
        quiet = self._quiet_until(b)
        if now < quiet:
            return quiet
        key = (KEY_UNSENT, mid, q)
        with self._cond:
            first = self.first_due.setdefault(key, now)
            asked = self.asked_at.get(q)
            again = self.again_at.get(key, now)
        if now < again:
            return again
        if (asked is None or asked.at < first) and now < first + LOOK_WAIT_S:
            return first + LOOK_WAIT_S
        if asked is not None and asked.code == TURN_RUNS and now - asked.at < TURN_RUNS_S:
            return asked.at + TURN_RUNS_S
        with self._cond:
            source = self._sources.get(pair)
        if source is None:
            source = source_of(d, mid, q)
            with self._cond:
                self._sources[pair] = source
        if source.held_at_send and mid not in d.books.put_back_ids(q):
            return None             # the send said it would be held; looked at again later
        behind = hand is not None
        if behind and hand.told_at is None:
            return None             # its sender is told after the hand's notice has gone
        to = told_to(d, q, source, sender_only=behind)
        reason = self.reason_for(q, mid) or self._held_by_daemon(b, mid) or NOT_ASKED
        text = unsent_text(message_id=mid, sender=source.shown_as, recipient=q,
                           tool=tool_name(b.adapter, d.kinds), queued_at=row.queued_at,
                           reason=reason, now=now)
        if to:
            came_to, to = tell(key, to, text, {"message_id": mid, "recipient": q})
            if came_to == PENDING:
                return self._try_later(key, now)
        if not to:
            log.warning("unseen: message %s to %s waits unsent, and nobody can be told; "
                        "moxi doctor lists it", mid, q)
            with self._cond:
                self._nobody.add(pair)
        with self._cond:
            self.told_unsent.add(pair)
            self.first_due.pop(key, None)
        return None

    def _held_by_daemon(self, b, message_id: str) -> str | None:
        """The daemon's own hold on a row it hasn't pushed: launcher's stuck mark, or a
        cache gone cold."""
        d = self.daemon
        with d._lock:
            pushed = message_id in b.delivered
            stuck = bool(b.session_id) and d.stuck_holds_logged.get(b.qualified) == b.session_id
        if pushed:
            return None
        if stuck:
            return STUCK
        try:
            from . import cache

            if d._read(b, quiet=True).kind not in cache.PASSING:
                return COLD
        except Exception:                                      # noqa: BLE001
            return None
        return None

    def _say_nobody(self) -> None:
        """Keep `moxi doctor`'s record of unsent mail nobody could be told of in step."""
        with self._cond:
            now = frozenset(self._nobody)
            if now == self._nobody_said:
                return
            self._nobody_said = now
        from moxi import doctor as moxi_doctor

        try:
            if now:
                listed_pairs = ", ".join(f"{mid} to {q}" for mid, q in sorted(now)[:5])
                moxi_doctor.record(
                    MODULE, f"{len(now)} message(s) wait unsent for a session that asks, "
                    "and no notice of them is known to have reached anyone: "
                    f"{listed_pairs}", key=NOBODY_RECORD,
                    problem="Messages wait unsent for a session that asks, and "
                            "nobody was told of them",
                    fix_words="Run moxi comms explain NAME MESSAGE-ID to see why "
                              "each waits; comms' connector.identity and "
                              "policy.queue_owner name who is told")
            else:
                moxi_doctor.clear(MODULE, NOBODY_RECORD)
        except Exception:                                      # noqa: BLE001
            log.exception("unseen: the doctor record could not be written")


# --------------------------------------------------------------------------- outside reads

def listed(*, env=None, include_ended: bool = False) -> list:
    """Every open hand (every hand with `include_ended`), read from comms.db with no
    daemon, by number."""
    return books_mod.read_hands(env=env, open_only=not include_ended)


def rows(*, env=None) -> list[dict]:
    """The open hands as `moxi comms unseen --json` prints them."""
    return [view(hand) for hand in listed(env=env)]


def doctor_rows(env=None) -> list:
    """A `warn` row for each open hand whose notice reached nobody: there was no name to
    tell, or its send ended for good without going."""
    from moxi.doctor import Row

    from .store.open import StoreRefused

    try:
        hands = listed(env=env)
    except StoreRefused:
        return []                       # the store's own rows say why it can't be read
    out = []
    for hand in hands:
        if hand.told_at is not None and not hand.told_to:
            out.append(Row(MODULE, f"unseen: {hand.message_id}", "warn",
                           f"message {hand.message_id} was sent into {hand.name}'s terminal "
                           f"{times.moment(hand.sent_at)} and hasn't shown there, and no "
                           "notice of it is known to have reached anyone",
                           problem="A message sent into a terminal has not shown "
                                   "there, and nobody was told of it",
                           fix_words=f"To resend, run moxi comms unseen --send-again "
                                     f"{hand.message_id} {hand.name} --as NAME, "
                                     "or end the message with moxi comms unseen --let-go "
                                     f"{hand.message_id} {hand.name} --as NAME"))
    return out


__all__ = [
    # keep-sorted start
    "CHOICES",
    "KEY_UNSEEN",
    "KEY_UNSENT",
    "LET_GO",
    "LOOK_WAIT_S",
    "MODULE",
    "NOTICE_AFTER_S",
    "QUIET_S",
    "REPORTS",
    "SENDER",
    "SEND_AGAIN",
    "TURN_RUNS",
    "Watch",
    "doctor_rows",
    "listed",
    "rows",
    "tool_name",
    "unseen_text",
    "unsent_text",
    "view",
    # keep-sorted end
]
