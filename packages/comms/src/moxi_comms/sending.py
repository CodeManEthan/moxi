"""The one send path: `moxi comms send` and `reply` and `moxi_comms.api.send` run it.

Every check a send makes, the machine line and the post are here, and none of
it prints. `run` hands back a `SendResult`: the outcome, the message id, one `Recipient`
per resolved name, the refusal when nothing was posted, the NOTEs, and `lines()`, the
verb's text. The CLI renders `lines()` and returns `exit_code`; a library caller branches
on the data. The rules the checks keep are the CLI's module docstring.
"""

from __future__ import annotations

import contextlib
import logging
import math
import os
import sys
import threading
import time
from dataclasses import dataclass, field

from moxi import exit as moxi_exit
from moxi import modules

from . import (attribution, cache, chat_address, claimfile, claimhold, config, constants, directory,
               envelope, kept_asks, machine_line, policy, wire, words)
from . import asks as asks_mod
from .claimhold import AdapterMismatch, ClaimUnreachable
from .envelope import scrub
from .client import (DaemonClient, DaemonError, DaemonNoAnswer, DaemonOffline,
                     DaemonTimeout, VersionMismatch)
from .record import RecordError
from .paths import comms_db
from .provision import NAMES
from .scoping import (GLOBAL, NAME_RE, identity_of, is_auto_name, project_key, qualify,
                      split_tag, tag_matches)
from .sender import SendFailed, SenderIdentity, operator_credential

log = logging.getLogger("comms.send")


#: What one step of a send came to, before it is a `SendResult`. These are not exit
#: codes: `_result` turns each into its outcome word and its `moxi.exit` code.
#: `_UNKNOWN` is a `send` that left this process and got no answer, so the message may
#: have been sent; `_AGAIN` is a daemon that answered "try again" and committed nothing;
#: `_COLD` is a recipient's cache comms could not read (an `unknown` read, a name that
#: unbound mid-check, a failed `session` query), so nothing was sent and the sender may
#: send again in a moment. A cold recipient is posted and held instead.
_OK, _REFUSED, _BLOCKED, _OFFLINE, _FAILED, _COLD, _USAGE, _UNKNOWN, _AGAIN = range(9)

#: An `agent-N` name's tier: its held mail ends with its binding.
TIER_EPHEMERAL = attribution.TIER_EPHEMERAL
#: A standing identity's tier: a provisioned identity, never refused as never bound.
TIER_STANDING = attribution.TIER_STANDING

#: What the operator's lane wears on the verb's own surface. Not a wire name: the
#: record's `post_as_user` takes the display off the operators row, so this is only what
#: the resolve query is scoped by and what a log line calls the sender. It is also the
#: operator's identity as a recipient, which `--held` is ignored for.
OPERATOR = "operator"

#: A recipient that is not bound, with or without `--held`: a new session's
#: start releases what waits, and a resume releases it on a warm read or after its
#: first turn.
NOT_BOUND_NOTE = ("NOTE: {name} is not bound right now. The message waits and reaches it "
                  "when a session of that name starts, or, if a session resumes, at the "
                  "resume when its cache is still warm and after its first turn when it "
                  "is not.")

#: `--held` to a bound chosen or standing recipient.
HELD_NOTE = ("NOTE: {name} reads this after its own next turn, or when its session is "
             "cleared, compacted or restarted. Nothing wakes it for this message alone.")

#: A bound recipient whose session has no turns endpoint yet: its adapter holds the mail.
WAITING_NOTE = ("NOTE: {name} is bound, but its session has had no turns endpoint for "
                "{age}, so its adapter holds the message until it finds one. A session "
                "that does not load turns' Claude plugin never gets one; `moxi comms "
                "doctor` lists the sessions waiting.")

#: A bound recipient whose adapter takes messages into its terminal one at a time and
#: asks the daemon before each (`asks` in the daemon's `session` answer, as in its
#: `agents` answer): the message waits in the queue until the terminal takes it.
HANDED_NOTE = ("NOTE: {name}: handed over when its terminal is free; Moxi tells you if it "
               "doesn't show there. If its session ends first, it waits for the name's "
               "next one.")
#: Added to `HANDED_NOTE` when the recipient's terminal host says its terminal holds more
#: than one session open (turns' `PutIn.sessions`, `several`): a message may run in the
#: session the person left, after `/clear` or a `/resume` back.
LEFT_SESSION = " It may be in the session the person left."
#: The turns interface whose `put_in` with no text says how many sessions are open.
SESSIONS_TURNS_INTERFACE = 14
#: How long a send waits, in all, for the terminal hosts it asks, in seconds: one bound
#: for every handed recipient together, asked at once.
SESSIONS_WAIT_S = 1.5

#: The same, in the connector's chat: the person there runs no command, so it says only
#: that the message is held.
WAITING_NOTE_CONNECTOR = ("NOTE: {name}'s session can't be reached right now, so the "
                          "message is held until it is reachable.")

#: The NOTE for the Claude apps' chat while no ring can wake it, in either vocabulary, and
#: what its name holds in `SendPlan.waiting`.
CHAT_ASLEEP = "chat-asleep"
CHAT_ASLEEP_NOTE = ("NOTE: {name}'s chat can't be woken right now, so it reads the message "
                    "when it next checks its messages.")

#: `--held` to a bound `agent-N`: only its current session releases it.
HELD_NOTE_SESSION_ONLY = ("NOTE: {name} reads this after its own next turn in this session "
                          "(when the operator types into it, or its first turn after a "
                          "/clear). Nothing wakes it for this message alone.")

#: `--held` with the operator among the recipients: the operator has no session,
#: so it goes as an ordinary message. Before the outcome line, exit 0.
HELD_IGNORED_OPERATOR = ("NOTE: --held was ignored for operator: the operator has no "
                         "session to hold it for, so it went as an ordinary message.")

#: `--steer` with the operator among the recipients: the operator has no session to
#: steer.
INTERRUPT_IGNORED_OPERATOR = ("NOTE: --steer was ignored for operator: the operator "
                              "has no session to steer, so it went as an ordinary message.")

INTERRUPT_IGNORED_OPERATOR_TOOL = ("NOTE: steer was ignored for operator: the operator "
                                   "has no session to steer, so it went as an ordinary "
                                   "message.")

#: `--steer` beside `--held`: one says go into a running turn, the other wait for the
#: next release point.
INTERRUPT_WITH_HELD = ("--steer asks for the message to go into a running turn, and "
                       "--held asks for it to wait for the recipient's next turn. They "
                       "can't both hold; nothing was sent. Drop one of them.")


#: A recipient a send that asked to steer can't steer, by the reason the daemon's
#: `session` answer gave (`steers_not`). It says only what is certain: this message
#: waits for the turn's end where the recipient is in one. `{harness}` is ` on <the
#: harness's name>`, or nothing where the binding's kind names no harness.
STEER_NOTES = {
    "director": "NOTE: only its lead can steer {name}; if it is in a turn, this waits "
                "until the turn ends.",
    "nobody": "NOTE: {name} takes no message mid-turn from another agent; if it is in a "
              "turn, this waits until the turn ends.",
    "harness": "NOTE: {name}'s session{harness} takes no message mid-turn; if it is in a "
               "turn, this waits until the turn ends.",
}
#: Added to a `STEER_NOTES` line when the sender set an expiry on this message.
STEER_EXPIRES = " It expires in {span}, whether or not that turn has ended."


# --------------------------------------------------------------------------- the person mark

#: `args.person` for the terminal's `send` and `reply`: run the person test
#: (`moxi.terminal.person()`) in this process when the send is the operator's lane. A bool
#: True is a mark the caller read where it sent (the comms page's server reads the page's
#: own); anything else, absent included, sends no mark, as every API caller does.
PERSON_TEST = "person-test"


def _person_mark(args) -> bool:
    """The person mark an operator's send carries: True only when `args.person` asks for
    the person test and it holds, or is a mark of True. A test that raises says no."""
    asked = getattr(args, "person", None)
    if asked is True:
        return True
    if asked != PERSON_TEST:
        return False
    import moxi.terminal

    try:
        return moxi.terminal.person() is True
    except Exception:  # noqa: BLE001 - a test that fails says no
        return False


# --------------------------------------------------------------------------- the result

#: What a send came to. The word is the reason, in `--json` and in `SendResult.outcome`;
#: the exit code says only what a script may do next, so a caller that needs the reason
#: reads the word, not the number. `unknown` is a send whose answer never came after it
#: was written: the message may have been sent.
OUTCOME_SENT, OUTCOME_WOULD_SEND, OUTCOME_REFUSED, OUTCOME_CACHE_UNREAD = (
    "sent", "would-send", "refused", "cache-unread")
OUTCOME_BLOCKED, OUTCOME_OFFLINE, OUTCOME_FAILED = "blocked", "offline", "failed"
OUTCOME_UNKNOWN = "unknown"
OUTCOMES = (OUTCOME_SENT, OUTCOME_WOULD_SEND, OUTCOME_REFUSED, OUTCOME_CACHE_UNREAD,
            OUTCOME_BLOCKED, OUTCOME_OFFLINE, OUTCOME_FAILED, OUTCOME_UNKNOWN)
#: Each outcome's exit code. A `refused` send exits `REFUSED`, or `USAGE` when what was
#: refused is the command's own shape (a missing `--posture`, a bad flag value). `TEMPFAIL`
#: only when nothing was done: an outcome that may have happened never exits it.
EXIT_CODES = {OUTCOME_SENT: moxi_exit.OK, OUTCOME_WOULD_SEND: moxi_exit.OK,
              OUTCOME_REFUSED: moxi_exit.REFUSED, OUTCOME_CACHE_UNREAD: moxi_exit.TEMPFAIL,
              OUTCOME_BLOCKED: moxi_exit.REFUSED, OUTCOME_OFFLINE: moxi_exit.TEMPFAIL,
              OUTCOME_FAILED: moxi_exit.ERROR, OUTCOME_UNKNOWN: moxi_exit.ERROR}
#: Each step's outcome and exit code.
_ENDS = {_REFUSED: (OUTCOME_REFUSED, moxi_exit.REFUSED),
         _USAGE: (OUTCOME_REFUSED, moxi_exit.USAGE),
         _BLOCKED: (OUTCOME_BLOCKED, moxi_exit.REFUSED),
         _OFFLINE: (OUTCOME_OFFLINE, moxi_exit.TEMPFAIL),
         _AGAIN: (OUTCOME_OFFLINE, moxi_exit.TEMPFAIL),
         _FAILED: (OUTCOME_FAILED, moxi_exit.ERROR),
         _UNKNOWN: (OUTCOME_UNKNOWN, moxi_exit.ERROR),
         _COLD: (OUTCOME_CACHE_UNREAD, moxi_exit.TEMPFAIL)}

#: How a posted message reaches one recipient:
#:   live       delivered now (a warm or fresh read, a person, or a free model);
#:   unchecked  delivered now as `live` is, but comms has no clock to read the cache by
#:              (`cache.NO_CLOCK_CODES`), so the delivery may wake a cold session;
#:   held-cold  held for the recipient's next release point whose read passes, its cache
#:              read cold or its session read `limit-blocked` (`cache.waits`);
#:   held-flag  held because the send carried `[held]`;
#:   waiting    the recipient is bound and its session has no endpoint, so its adapter
#:              holds the mail until it finds one; or it is the Claude apps' chat, and no
#:              ring can wake it, so it reads the mail when it next checks;
#:   unbound    no session holds the name; the message waits for one that does;
#:   operator   the operator, who has no session to hold for.
DELIVERY_LIVE, DELIVERY_HELD_COLD, DELIVERY_HELD_FLAG = "live", "held-cold", "held-flag"
DELIVERY_WAITING, DELIVERY_UNBOUND, DELIVERY_OPERATOR = "waiting", "unbound", "operator"
DELIVERY_UNCHECKED = "unchecked"
DELIVERIES = (DELIVERY_LIVE, DELIVERY_UNCHECKED, DELIVERY_HELD_COLD, DELIVERY_HELD_FLAG,
              DELIVERY_WAITING, DELIVERY_UNBOUND, DELIVERY_OPERATOR)

#: An `unchecked` recipient's reason.
UNCHECKED_NOTE = ("delivered now, unchecked: comms can't read {name}'s cache ({why}), so "
                  "this may wake a cold session.")


@dataclass(frozen=True)
class Refusal:
    """Why nothing was posted: a stable `code` to branch on and the verb's `text`."""

    code: str
    text: str


@dataclass(frozen=True)
class Recipient:
    """One resolved name of a send. `cold_at` is line zero's value for it, the time (epoch
    seconds) its cache goes or went cold, None when it is delivered live without a
    clock or the send carried `[held]`. `reason` says why the mail waits, or for an
    `unchecked` one why its cache was not read; None when there is nothing to say."""

    qualified: str
    delivery: str
    cold_at: int | None = None
    reason: str | None = None
    #: On a send that asked to steer: True where the daemon said the recipient's setting
    #: lets this sender in and its session takes messages mid-turn, and the message is
    #: delivered now (`live` or `unchecked`); False where the send said it can't
    #: (`STEER_NOTES`). It is no receipt: the recipient's adapter decides when the
    #: message comes. None in every other case, and on every send that didn't ask.
    steers: bool | None = None


@dataclass(frozen=True)
class SendResult:
    """What a send did, as data. `message_id` is set exactly when the message was posted;
    `refusal` exactly when the outcome is not `sent` or `would-send`. `recipients` holds
    one `Recipient` per resolved name on a send that posted or would post. `notes` are
    the NOTE lines, in the order the verb says them. `replies_until` is the Unix time
    until which the posted message takes replies, None when it takes none, a mark that
    was asked for and couldn't be kept included. `reply_notes` are the lines about a
    posted reply that the module that keeps questions answered, worded for a sender who
    can run no command: its lines, and on a failure `not marked` with the reason and
    `STILL_OPEN`, never its commands; empty on every other send. `lines()` is the
    verb's text."""

    outcome: str
    message_id: str | None = None
    recipients: tuple = ()
    refusal: Refusal | None = None
    notes: tuple = ()
    said: tuple = ()
    #: The verb's `moxi.exit` code; None reads the outcome's (`EXIT_CODES`).
    code: int | None = None
    replies_until: float | None = None
    reply_notes: tuple = ()

    @property
    def exit_code(self) -> int:
        return EXIT_CODES[self.outcome] if self.code is None else self.code

    @property
    def posted(self) -> bool:
        return self.message_id is not None

    def lines(self) -> list[str]:
        """The verb's output, one string per line, exactly as `moxi comms send` prints
        it."""
        return [line for said in self.said for line in str(said).split("\n")]


@dataclass
class _Capture:
    """What a running send has said and kept, for its result."""

    said: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    refusal: Refusal | None = None
    plan: object = None
    operator_lane: bool = False
    message_id: str | None = None
    #: The send's exit code when it posted but something after the post failed (its
    #: questions weren't recorded); None reads the outcome's.
    code: int | None = None
    #: Until when the posted message takes replies, as the daemon said it kept the mark.
    replies_until: float | None = None
    #: What the asks provider answered about the posted reply, with no command
    #: (`SendResult.reply_notes`).
    reply_notes: tuple = ()
    #: The identity a delete went out as while the operator's stamp in its environment
    #: was ignored (`claimhold.sender_verdict`); None when no stamp was.
    stamp_ignored: str | None = None


# --------------------------------------------------------------------------- the sender

@dataclass(frozen=True)
class Sender:
    """Who a send is from. Each form is answered as the verb answers this process:

      * `Sender.session()`: this process's stamps and its session's claim socket
        (`MOXI_COMMS_CLAIM_SOCKET`), or the operator's lane when this terminal is it;
      * `Sender.socket(path)`: the claim socket at `path` (one under comms' runtime
        directory), asked from inside its session;
      * `Sender.claim(server)`: a `ClaimServer` this process holds, through its socket;
      * `Sender.operator(user_id)`: the operator's lane, refused inside a session.

    One more kind is comms' own and not part of its interface: `Sender.bound(identity,
    token)`, a session's live binding that comms' tools send as from inside the daemon,
    through its in-process client. It is handed to `run` and `delete` as `sender=`,
    never read from an environment.
    """

    kind: str
    path: str | None = None
    user_id: str | None = None
    #: A bound sender's identity and its live binding's credential, as the daemon's
    #: in-process client presents it (`Daemon.live_credential`).
    identity: str | None = None
    token: str | None = field(default=None, repr=False)
    #: A bound sender's second look at its binding: `(identity, token)` as the daemon
    #: holds it now, or None when the session holds no live binding.
    reread: object = field(default=None, repr=False, compare=False)

    @classmethod
    def session(cls) -> "Sender":
        return cls("session")

    @classmethod
    def socket(cls, path) -> "Sender":
        return cls("socket", path=str(path))

    @classmethod
    def claim(cls, server) -> "Sender":
        return cls("claim", path=str(server.socket_path))

    @classmethod
    def operator(cls, user_id: str) -> "Sender":
        return cls("operator", user_id=str(user_id))

    @classmethod
    def bound(cls, identity: str, token: str, *, reread=None) -> "Sender":
        """A session's live binding, as comms' tools send from inside the daemon: the
        identity a tool token's row maps to and the credential of that identity's live
        binding (`Daemon.live_credential`). No claim socket is read. The daemon still
        checks the credential against the binding on every post. `reread()` answers the
        binding as it is now, `(identity, token)` or None, and is asked once when the
        daemon refuses the credential."""
        return cls("bound", identity=str(identity), token=str(token), reread=reread)

    def sender_env(self, base) -> dict:
        """`base` as the verb would see this sender's process: the claim socket named,
        or the operator's stamp set with no claim socket. A bound sender has no
        environment: it is handed to `run` itself."""
        from .sender import OPERATOR_ENV

        if self.kind == "bound":
            raise TypeError("a bound sender sends only from inside comms' daemon, handed "
                            "to the send itself")
        env = dict(base)
        if self.kind in ("socket", "claim"):
            env[claimhold.CLAIM_SOCKET_ENV] = self.path
        elif self.kind == "operator":
            env.pop(claimhold.CLAIM_SOCKET_ENV, None)
            env[OPERATOR_ENV] = self.user_id
        return env

    def sender_identity(self) -> SenderIdentity:
        """A bound sender's identity as the verb posts as it: its qualified name, as the
        binding holds it, with the name and scope it spells."""
        name, scope = split_tag(self.identity or "")
        return SenderIdentity(qualified=self.identity, scope=scope or GLOBAL, name=name)


class Context:
    """Everything the verbs need that is not an argument.

    Which backend the verb talks to is the selection seam: `--backend`, then
    `MOXI_COMMS_BACKEND`, then the config file, then the default (`local`). On the mock and
    on `local` the record is a file this process can open, so it opens it.

    `deadline` is seconds, passed to every daemon call, to the claim socket's call and to
    the local record's busy timeout; None keeps each one's own default (the verb's).

    A send runs with a capture open (`run`): what it says is kept for its `SendResult`
    instead of printed, with the refusal and the NOTEs as data beside it.

    `daemon` is the client every daemon call goes through, in place of a new socket
    connection per call: comms' tools pass the daemon's in-process client
    (`mcp.inprocess`). None connects to the daemon socket, as the verbs do.

    `cures` is the vocabulary a refusal or a note names its cure in (`CURES`): `cli`,
    the verb's command lines and flags; `tool`, the names and parameters of comms'
    tools, so an agent that has only the tools can act on every cure it is given; or
    `connector`, the tools' words narrowed to the connector's own tools and parameters
    (`send` with `reply_to` for a reply, no reply tool, no `new`).

    `when_asks_open` says what an open single-reply ask does to a send (`ASKS_OPEN`):
    `refuse`, the verb's rule, refuses a plain send while one is open; `note` posts it,
    and any send, a reply included, carries a NOTE listing the asks still open from its
    recipients other than the one it answers. Only the connector's tools pass `note`.

    `close` closes the record the context opened for itself; a `record` given at
    construction is the caller's, and stays open.
    """

    def __init__(self, record=None, db_path=None, socket_path=None, env=None, out=None,
                 backend=None, clock=None, deadline: float | None = None, daemon=None,
                 cures: str = "cli", when_asks_open: str = "refuse"):
        if cures not in CURES:
            raise ValueError(f"cures must be one of {', '.join(CURES)}, not {cures!r}")
        if when_asks_open not in ASKS_OPEN:
            raise ValueError(f"when_asks_open must be one of {', '.join(ASKS_OPEN)}, not "
                             f"{when_asks_open!r}")
        self.cures = cures
        self.when_asks_open = when_asks_open
        self.env = env if env is not None else os.environ
        self.deadline = deadline
        self._client = daemon
        self.capture: _Capture | None = None
        #: The verb's clock: the single-reply check reads an ask's age against it.
        #: Injectable, so a rig can age an ask.
        self.clock = clock or time.time
        self.db_path = db_path or comms_db()
        self.socket_path = socket_path
        self.out = out or sys.stdout
        self.backend = backend
        self._record = record
        self._opened_record = False
        self._backend_name = None

    def backend_name(self) -> str:
        """Which backend this process is on, by the selection seam and nothing else.

        Resolved once per verb (flag > MOXI_COMMS_BACKEND > the config file > the
        default) and kept, because a flip is a config line plus a daemon restart.
        """
        if self._backend_name is None:
            from . import record as gw
            self._backend_name = gw.backend_name(self.backend, env=self.env)
        return self._backend_name

    @property
    def record(self):
        if self._record is None:
            from . import record as gw
            name = self.backend_name()
            if name == gw.MOCK:
                from .mock_record import MockRecord
                store = self.env.get(constants.MOCK_BACKEND_ENV)
                if not store:
                    raise SystemExit(
                        "comms is pointed at the mock record and has no store: set "
                        "MOXI_COMMS_MOCK_BACKEND=<store.json>.")
                self._record = MockRecord(store)
            else:
                # In-process, like the mock and for the same reason: the record is a
                # file this process may open. Reads are direct WAL reads and writes are
                # direct inserts, so `moxi comms send` lands and `moxi comms history` answers with
                # the daemon down; delivery is what waits for the daemon's boot rescan.
                self._record = gw.open_record(name, env=self.env,
                                                busy_timeout=self.deadline)
            self._opened_record = True
        return self._record

    def close(self) -> None:
        """Close the record this context opened, so none of its connections outlives the
        verb; a record given at construction is left open."""
        if self._opened_record and self._record is not None:
            record, self._record, self._opened_record = self._record, None, False
            record.close()

    @contextlib.contextmanager
    def db(self):
        """Read-only directory access; the writer role owns the file (0600)."""
        conn = directory.connect(self.db_path, read_only=True)
        try:
            yield conn
        finally:
            conn.close()

    def daemon(self) -> DaemonClient:
        """A connection to the daemon, once its hello has agreed a comms wire version.
        A version it refuses raises `VersionMismatch`, and a daemon that doesn't answer
        `DaemonOffline`, which every verb answers with exit 75, so no verb writes a token
        or reads an answer its daemon does not speak. With a client given at
        construction, that client, once its `connect` has said the daemon is there; its
        `close` leaves it ready for the next call."""
        if self._client is not None:
            return self._client.connect()
        return (DaemonClient(self.socket_path) if self.deadline is None else
                DaemonClient(self.socket_path, timeout=self.deadline)).connect()

    def say(self, text: str = "") -> None:
        if self.capture is not None:
            self.capture.said.append(text)
        else:
            print(text, file=self.out)

    def refuse(self, code: str, text: str) -> None:
        """Say a refusal, and keep it as the send's refusal: nothing was posted."""
        if self.capture is not None:
            self.capture.refusal = Refusal(code, text)
        self.say(text)

    def note(self, text: str) -> None:
        """Say a NOTE, and keep it among the send's notes."""
        if self.capture is not None:
            self.capture.notes.append(text)
        self.say(text)


#: The vocabularies a cure is named in: the verb's command lines and flags, the names
#: and parameters of comms' tools, or those of the connector's tools. The connector
#: shares every tools' text that names nothing it lacks; the few that differ are
#: rendered by `_connector`.
CURES_CLI, CURES_TOOL, CURES_CONNECTOR = "cli", "tool", "connector"
CURES = (CURES_CLI, CURES_TOOL, CURES_CONNECTOR)


#: What an open single-reply ask does to a send: refuse a plain send, or post it with a
#: NOTE listing the asks.
ASKS_OPEN_REFUSE, ASKS_OPEN_NOTE = "refuse", "note"
ASKS_OPEN = (ASKS_OPEN_REFUSE, ASKS_OPEN_NOTE)


def _tool(ctx) -> bool:
    """Does `ctx` name cures in the tools' words, comms' tools' or the connector's? A
    caller's own stand-in context, with no `cures`, names them as the verb does."""
    return getattr(ctx, "cures", CURES_CLI) in (CURES_TOOL, CURES_CONNECTOR)


def _connector(ctx) -> bool:
    """Does `ctx` name cures in the connector's words?"""
    return getattr(ctx, "cures", CURES_CLI) == CURES_CONNECTOR


def _noting(ctx) -> bool:
    """Does an open single-reply ask post a send with a NOTE, not refuse it? A caller's
    own stand-in context, with no `when_asks_open`, refuses as the verb does."""
    return getattr(ctx, "when_asks_open", ASKS_OPEN_REFUSE) == ASKS_OPEN_NOTE


def _keep(ctx, **facts) -> None:
    """Keep facts of the send (its plan, its message id) for its `SendResult`, when a
    capture is open."""
    capture = getattr(ctx, "capture", None)
    if capture is not None:
        for name, value in facts.items():
            setattr(capture, name, value)


def _refuse(ctx, code: str, text: str) -> None:
    """`ctx.refuse`, or `ctx.say` on a context without one (a caller's own stand-in for
    `_bodies`, which needs only `say` and `record`)."""
    refuse = getattr(ctx, "refuse", None)
    if refuse is None:
        ctx.say(text)
    else:
        refuse(code, text)




def _reply(args, ctx: Context, *, bound=None) -> int:
    """`moxi comms reply <id>`: read the message it answers, then send to the name its
    author (or, for your own message, its recipients) holds."""
    try:
        original = ctx.record.get_message(args.message_id)
    except RecordError as exc:
        # A read that raised is not "no such message": the original may carry an audience
        # the reply has to copy, and posting blind would drop it.
        _refuse(ctx, "record-unreadable",
                f"{exc}\nThe record could not be read, so there is nothing to reply to yet. "
                "Nothing was sent.")
        return _FAILED
    if original is None:
        _refuse(ctx, "no-such-message",
                f"no message {args.message_id} in the record — nothing to reply to.")
        return _REFUSED
    with ctx.db() as db:
        author = attribution.from_record(db, original)
    if author.tier == "unknown":
        _refuse(ctx, "unknown-author",
                f"message {args.message_id} has an author comms cannot identify — "
                "there is no name to reply to.")
        return _REFUSED
    # Whom it goes to waits for the sender: a reply to your own message goes to that
    # message's recipients, not back to you (`_reply_targets`). One room: the reply goes
    # to #names whatever room the referent sits in.
    return _send(args, ctx, tags=None, reply_to=original.id, channel_room=NAMES,
                 referent=original, author=author, bound=bound)




#: A reply to your own message whose line zero is not a machine line: no recipient to
#: read, so nothing to send to.
REPLY_OWN_UNREADABLE = ("msg {id} is your own, and comms cannot read whom it was sent to, "
                        "so a reply has no one to go to. Send it as a new message with "
                        "moxi comms send. Nothing was sent.")
#: A reply to your own message that went to no one but you.
REPLY_OWN_ALONE = ("msg {id} is your own and went to no one but you, so a reply has no one "
                   "to go to. Send it as a new message with moxi comms send. Nothing was sent.")
#: The two above, with the cure in the tools' words.
REPLY_OWN_UNREADABLE_TOOL = ("msg {id} is your own, and comms cannot read whom it was sent "
                             "to, so a reply has no one to go to. Send it as a new message "
                             "with the send tool. Nothing was sent.")
REPLY_OWN_ALONE_TOOL = ("msg {id} is your own and went to no one but you, so a reply has no "
                        "one to go to. Send it as a new message with the send tool. Nothing "
                        "was sent.")


def _identity_named(tag: str) -> str:
    """The identity a tag names, spelled as `qualify` spells it: the one rule,
    `scoping.identity_of`."""
    return identity_of(tag)


def _reply_targets(ctx: Context, sender, author, referent):
    """`moxi comms reply`'s recipients, once the sender is known: `(tags, the "replying to"
    line)`, or an exit code once a refusal is said.

    Someone else's message: its author. Your own (the author's qualified name is the
    sender's, whatever its attribution): the identities it was sent to, each line-zero
    tag as written, read by the one name rule and never in the sender's scope, with the
    sender left out. Each identity once, in line-zero order."""
    if author.qualified != sender.qualified:
        return [author.qualified], (
            f"replying to {author.qualified} "
            f"({author.tier}, {attribution.rendered(author.attribution)}) in {NAMES}")
    ml = machine_line.parse(referent.content)
    if ml is None:
        _refuse(ctx, "reply-own-unreadable",
                (REPLY_OWN_UNREADABLE_TOOL if _tool(ctx) else REPLY_OWN_UNREADABLE)
                .format(id=referent.id))
        return _REFUSED
    seen, tags = set(), []
    for tag in ml.recipients:
        identity = _identity_named(tag)
        if identity == sender.qualified or identity in seen:
            continue
        seen.add(identity)
        tags.append(tag)
    if not tags:
        _refuse(ctx, "reply-own-alone",
                (REPLY_OWN_ALONE_TOOL if _tool(ctx) else REPLY_OWN_ALONE)
                .format(id=referent.id))
        return _REFUSED
    names = ", ".join(_identity_named(t) for t in tags)
    return tags, (f"replying to your own msg {referent.id}, so it goes to that message's "
                  f"recipients: {names} in {NAMES}")


def _resolve_frame(tag: str, reply_to, sender, operator_id) -> dict:
    """The `resolve` frame for one recipient: a reply also names its referent and its
    sender, so the daemon can say whether a send-only name's message takes it. A daemon
    without marks reads the name alone."""
    frame = {"name": tag}
    if reply_to is not None and sender is not None:
        frame.update(reply_to=str(reply_to), sender=sender.qualified,
                     operator=operator_id is not None)
    return frame


def send_only_refusal(qualified: str, env=None) -> str:
    """The send and reply verbs' refusal of a send-only recipient, in the words the
    config file's `[policy] labels` gives that identity (else "a send-only identity")."""
    what = policy.for_env(env).refusal_words(qualified)
    return (f"{qualified} is {what} and receives no mail; nothing was sent. A brief that "
            "wants a report names whom to report to.")


#: What each way a refused verdict ends is, as a send's step.
_VERDICT_ENDS = {claimhold.END_REFUSED: _REFUSED, claimhold.END_FAILED: _FAILED,
                 claimhold.END_OFFLINE: _OFFLINE}


def _refused_by(ctx, refused: claimhold.Refused) -> int:
    """Say `refused` as the send's refusal and answer its step."""
    _refuse(ctx, refused.code, refused.text)
    return _VERDICT_ENDS.get(refused.end, _REFUSED)


def _claim_sender(ctx: Context, path):
    """The identity and answer read from this session's claim, or an exit code once a
    refusal that leaves no identity is said (`claimhold.claim_sender`)."""
    answer, refused = claimhold.claim_sender(path, timeout=ctx.deadline)
    if refused is not None:
        return _refused_by(ctx, refused)
    return _claim_identity(answer), answer


def _claim_identity(answer: dict) -> SenderIdentity:
    claim = answer.get("claim") or {}
    return SenderIdentity(qualified=claim["qualified"], scope=claim["scope"],
                          name=claim["name"])


def _claim_token(ctx: Context, sender: SenderIdentity, answer: dict):
    """Apply every send-time claim check (`claimhold.token_refusal`). Return its token
    or an exit code."""
    refused = claimhold.token_refusal(sender.qualified, answer)
    if refused is not None:
        return _refused_by(ctx, refused)
    return answer["token"]


def _send(args, ctx: Context, *, tags, reply_to, channel_room, referent=None,
          author=None, bound=None) -> int:
    project = project_key(env=ctx.env)
    if bound is not None:
        # comms' tools, inside the daemon: the session's live binding is handed in, so no
        # claim socket and no stamp is read.
        return _send_resolved(args, ctx, sender=bound.sender_identity(), operator_id=None,
                              tags=tags, reply_to=reply_to, channel_room=channel_room,
                              project=project, referent=referent, author=author,
                              bound=bound)
    # Who this process sends as: the one check `whoami` makes too.
    verdict = claimhold.sender_verdict(ctx.env, timeout=ctx.deadline)
    if verdict.refused is not None:
        return _refused_by(ctx, verdict.refused)
    if verdict.lane == claimhold.LANE_AGENT:
        return _send_resolved(args, ctx, sender=_claim_identity(verdict.answer),
                              operator_id=None, tags=tags, reply_to=reply_to,
                              channel_room=channel_room, project=project,
                              referent=referent, claim_answer=verdict.answer,
                              claim_path=verdict.path, author=author,
                              stamp_ignored=verdict.stamp_ignored)
    # The operator is not an agent and borrows nothing: no bundle, no seat, no name on
    # the wire (the record reads the display off the operators row). Its identity is
    # the global `operator`; no scope of anyone's decides what a name means.
    sender = SenderIdentity(qualified=OPERATOR, scope=GLOBAL)
    return _send_resolved(args, ctx, sender=sender, operator_id=verdict.user_id, tags=tags,
                          reply_to=reply_to, channel_room=channel_room, project=project,
                          referent=referent, author=author)


def operator_token(ctx: Context, room: str = NAMES):
    """The operator's credential for a post in `room`, read the declared way
    (`operator_credential`): `(token, None)`, or `(None, the refusal)` when it doesn't
    resolve. A send, a remove and `whoami` read it here."""
    try:
        with ctx.db() as db:
            token, _channel_id = operator_credential(db, room=room, env=ctx.env)
    except (SendFailed, RecordError) as exc:
        return None, claimhold.Refused("credential", str(exc), claimhold.END_FAILED)
    return token, None


def _send_only_row(name: str, env):
    """`name`'s `reserved` row that isn't freed, read from comms.db without writing: None
    when there is none, and `UNREAD` when the store can't be read (an older store, a
    store that isn't there yet), so the daemon decides."""
    import sqlite3

    from . import reserved
    from .store import StoreRefused
    from .store.open import open_read

    try:
        conn = open_read(env=env)
    except (StoreRefused, sqlite3.Error, OSError):
        return UNREAD
    try:
        conn.row_factory = sqlite3.Row
        return reserved.lookup(conn, name)
    except sqlite3.Error:
        return UNREAD
    finally:
        conn.close()


#: What `_send_only_row` answers when the store can't be read.
UNREAD = object()


def _send_reserved(args, ctx: Context, *, module: str | None, name: str, tags) -> int:
    """A send under the send-only name `name`: its token, read through this process's
    credential chain, presented to the daemon's `send`. With `module`, a module's send
    under a name reserved for it (`api.send_as`); without, a program's send under a
    name it registered (`moxi comms send --as`, `api.send_under`), refused inside a live
    session before the token is read. The daemon checks the token against the row, and
    refuses a sender inside a live session."""
    from . import reserved, secrets

    if "@" in name or not NAME_RE.match(name) or is_auto_name(name):
        _refuse(ctx, "not-reserved", f"{name!r} is not a send-only name: a send-only name "
                "is bare and global. Nothing was sent.")
        return _USAGE
    row = _send_only_row(name, ctx.env)
    if module is None:
        code = _registered_refusal(ctx, name, row)
        if code is not None:
            return code
        holder = reserved.PROGRAM_HOLDER
    else:
        if row is not UNREAD and reserved.held_by_program(row):
            _refuse(ctx, "not-reserved", f"{name} is registered by a program, not reserved "
                    f"for {module}. Nothing was sent.")
            return _REFUSED
        holder = reserved.MODULE_HOLDER
    sid, owner = reserved.credential(name, module, holder)
    whose = f" for {module}" if module else ""
    try:
        with secrets.keyring_pass() if getattr(args, "check", False) else contextlib.nullcontext():
            chain = secrets.from_config(env=ctx.env)
            token = chain.get(sid, owner=owner)["value"]
    except secrets.SecretNotFound:
        _refuse(ctx, "credential",
                f"comms holds no token for {name}{whose} in this process's "
                "credential chain — nothing was sent. Run `moxi doctor`.")
        return _REFUSED
    except secrets.KeyringUnavailable as exc:
        _refuse(ctx, exc.code, f"{exc} Nothing was sent.")
        return _FAILED
    except secrets.SecretError as exc:
        _refuse(ctx, "credential", f"{exc} Nothing was sent. Run `moxi doctor`.")
        return _FAILED
    sender = SenderIdentity(qualified=name, scope=GLOBAL, name=name)
    return _send_resolved(args, ctx, sender=sender, operator_id=None, tags=tags,
                          reply_to=None, channel_room=NAMES,
                          project=project_key(env=ctx.env), reserved_token=token)


def _registered_refusal(ctx: Context, name: str, row) -> int | None:
    """Refuse a program's send under `name` that can't be one, in words that say why: a
    process inside a live session, a module's name, or a name no program registered. A
    store that can't be read refuses nothing here: the daemon decides."""
    from . import reserved

    place = reserved.session_place()
    if place == reserved.INSIDE:
        _refuse(ctx, "name-reserved", f"a send under a send-only name from inside a "
                f"session: {name} sends only from a process outside every session. "
                "Nothing was sent.")
        return _REFUSED
    if place == reserved.UNPLACED:
        _refuse(ctx, "name-reserved", "comms can't tell whether this process is inside a "
                f"session, so it sends nothing under {name}. Nothing was sent.")
        return _REFUSED
    if row is UNREAD or reserved.held_by_program(row):
        return None
    if row is not None and row["state"] != reserved.UNOWNED:
        whose = (f"{name} is reserved for {row['module']}, which sends under it from its "
                 "own code" if row["state"] == reserved.ACTIVE else
                 reserved.module_words(row))
        _refuse(ctx, "module-reserved", f"{whose}; --as sends only under a name "
                "registered with `moxi comms send-only add`. Nothing was sent.")
        return _REFUSED
    _refuse(ctx, "not-registered", f"{reserved._not_registered(name, row)}. Nothing was "
            "sent.")
    return _REFUSED


#: The refusal code of each reason `scoped.state` gives for a scoped sender that can't
#: send.
SCOPED_REFUSALS = {"undeclared": "scoped-undeclared", "conflict": "scoped-conflict",
                   "unreadable": "scoped-unreadable"}


def _scoped_state(module: str, parent: str, word, env):
    """`scoped.state` for `module`'s scoped sender for `parent`, read from comms.db
    without writing; a store that can't be opened reads as `unreadable`."""
    import sqlite3

    from . import scoped
    from .store import StoreRefused
    from .store.open import open_read

    try:
        conn = open_read(env=env)
    except (StoreRefused, sqlite3.Error, OSError):
        return scoped.state(None, module, parent, word)
    try:
        return scoped.state(conn, module, parent, word)
    finally:
        conn.close()


def _send_scoped(args, ctx: Context, *, module: str, parent: str, word, tags,
                 seen: dict | None = None) -> int:
    """A send under `module`'s scoped sender for `parent`: refused when it can't send now
    (`scoped.state`) or when `tags` name anyone but the parent, before the token is read;
    then the module's token for the word, read through this process's credential chain,
    presented to the daemon's `send`, which checks the same again and refuses a sender
    inside a live session. `seen` gets the word under `word` once the scoped sender can
    send."""
    from . import reserved, scoped, secrets

    got = _scoped_state(module, parent, word, ctx.env)
    if not got.can_send:
        _refuse(ctx, SCOPED_REFUSALS[got.reason], f"{got.why}. Nothing was sent.")
        return _REFUSED
    if seen is not None:
        seen["word"] = got.word
    others = sorted({identity_of(t) for t in tags} - {got.parent})
    if others or not tags:
        said = (f", not to {', '.join(others)}" if others else
                ": name it as the one recipient")
        _refuse(ctx, "scoped-recipient", f"{got.qualified} sends only to {got.parent}"
                f"{said}. Nothing was sent.")
        return _REFUSED
    try:
        chain = secrets.from_config(env=ctx.env)
        token = chain.get(scoped.secret_id(got.word), owner=reserved.owner(module))["value"]
    except secrets.SecretNotFound:
        _refuse(ctx, "credential",
                f"comms holds no token for {module}'s scoped sender word {got.word} in "
                "this process's credential chain — nothing was sent. Run `moxi doctor`.")
        return _REFUSED
    except secrets.SecretError as exc:
        _refuse(ctx, "credential", f"{exc} Nothing was sent. Run `moxi doctor`.")
        return _FAILED
    name, scope = split_tag(got.qualified)
    sender = SenderIdentity(qualified=got.qualified, scope=scope or GLOBAL, name=name)
    return _send_resolved(args, ctx, sender=sender, operator_id=None, tags=[got.parent],
                          reply_to=None, channel_room=NAMES,
                          project=project_key(env=ctx.env), reserved_token=token,
                          scoped=True)


def _send_resolved(args, ctx: Context, *, sender, operator_id, tags, reply_to,
                   channel_room, project, referent=None, claim_answer=None,
                   claim_path=None, author=None, reserved_token=None, bound=None,
                   scoped: bool = False, stamp_ignored: bool = False) -> int:
    """Everything a send does once it knows WHO is sending: the checks, the machine
    line, the length cap and the post.

    Two lanes reach here and differ at the posting seam. An agent presents its live
    claim token to the daemon; the operator presents the operator's credential to the
    daemon. The daemon is the one writer either way. Everything around that seam is
    shared: both lanes type the same machine line, obey the same `max_content_length`,
    and print the same `sent <id>` line.

    Every refusal is made by `_send_checks`, in its one order, before anything is
    posted; this function composes, posts and prints what the checks planned. Two
    refusals follow the checks here, because they need the composed bodies and the
    credential: a message `_bodies` refuses (too long to send at all, or ending in a
    words line) and a credential that will not resolve. `--check` runs all of this and
    stops right before the post (`_say_would_send`), so it refuses wherever send would,
    in send's words.

    `author` is `moxi comms reply`'s: the referent's author, from which `_reply_targets` takes
    the recipients now that the sender is known, and says the "replying to" line. A reply
    is never held to the never-bound check: its names come from the record.

    `bound` is a `Sender.bound`: its token is presented as the claim's would be, and a
    refused one is checked against the binding once more (`_post_bound`).

    `scoped` says `sender` is a scoped sender, posted with `reserved_token` only to a
    daemon whose hello lists `scoped-senders`.

    `stamp_ignored` says the operator's stamp is in this process's environment and its
    claim holder answered for it with an identity (`claimhold.sender_verdict`): a send
    that goes out says so in one line (`claimhold.STAMP_IGNORED`).

    A send that carries the operator's words gets one NOTE when they won't count as the
    operator's where they are read (`_words_note`); it goes out all the same.
    """
    typed_names = author is None
    if not typed_names:
        got = _reply_targets(ctx, sender, author, referent)
        if isinstance(got, int):
            return got
        tags, line = got
        ctx.say(line)
    code, plan = _send_checks(args, ctx, sender=sender, operator_id=operator_id, tags=tags,
                              reply_to=reply_to, project=project, referent=referent,
                              claim_answer=claim_answer, typed_names=typed_names)
    if plan is None:
        return code
    _keep(ctx, plan=plan, operator_lane=operator_id is not None)

    # The correlation token goes INTO the machine line: a post carries no reply field,
    # so the record is the only place a reply's referent can live,
    # and it lives there self-describingly. The marks go as keywords, never read off
    # `args`.
    expires_at = (None if plan.expires_in is None
                  else math.floor(ctx.clock()) + plan.expires_in)
    bodies = _bodies(args, ctx, plan.resolved, reply_to, plan.audience,
                     next_turn=plan.flagged, cold_at=plan.cold_at, posture=plan.posture,
                     interrupt=plan.interrupt, expires_at=expires_at, tail=plan.tail,
                     **plan.marks)
    if bodies is None:
        return _REFUSED             # _bodies said why
    plan.words_note = _words_note(args, ctx, sender, operator=operator_id is not None)
    token = None
    if operator_id is not None:
        # The operator's lane needs a credential like every other lane: the holder's own
        # token out of the store, read the declared way.
        token, refused = operator_token(ctx, channel_room)
        if refused is not None:
            return _refused_by(ctx, refused)
    if getattr(args, "check", False):
        # `--check` stops here, at the post: every refusal above is send's own, said in
        # send's words with send's exit code, and nothing below has run. No post, no
        # record.
        _say_would_send(ctx, plan, len(bodies))
        return _OK
    (body,) = bodies
    if operator_id is None:
        posted = (_post_bound(ctx, sender, bound, body) if bound is not None else
                  _post_reserved(ctx, sender, reserved_token, body, scoped=scoped,
                                 replies_until=getattr(args, "replies_until", None))
                  if reserved_token is not None else
                  _post_from_claim(ctx, claim_path, sender, claim_answer["token"], body))
    else:
        posted = _post_as_operator(ctx, operator_id, token, body,
                                   person=_person_mark(args))
    if isinstance(posted, int):
        return posted
    message_id = str(posted)
    _keep(ctx, message_id=message_id)
    ctx.say(f"sent {message_id} to {', '.join(plan.resolved)} in {channel_room}")
    held, tiers = plan.held, plan.tiers
    # Posted, and queued by the daemon for each cold one's next release point (a flagged
    # send's too): its lines right after the `sent` line, which scripts read for the id.
    _say_cold(ctx, plan)
    _say_unchecked(ctx, plan)
    _after_post(ctx, plan, message_id=message_id, sender=sender, reply_to=reply_to)
    # What an open thread's sender learns from its own send: none of these opens with a
    # caller's line marker or carries an id.
    for line in plan.sent_lines:
        ctx.say(line)
    if stamp_ignored:
        ctx.say(claimhold.STAMP_IGNORED.format(verb="Sent", name=sender.qualified))
    _say_notes(ctx, plan)
    if held:
        # The outcome line, last: `tail -1` says the message was held, and when
        # each held recipient reads it.
        ctx.say(_held_last_line(held, tiers=tiers, operator=operator_id is not None))
    return _OK


#: The NOTE a send that carries the operator's words gets when they won't count as the
#: operator's where they are read; `{why}` is the words test's own reason.
WORDS_NOTE = "NOTE: these words won't count as the operator's: {why}"


def _words_note(args, ctx: Context, sender: SenderIdentity, *, operator: bool) -> str | None:
    """`WORDS_NOTE` for a send that carries the operator's words (`args.words`) when the
    test their reader makes (`moxi_comms.api.operator_words`) would not count them,
    asked now with the sender's name and the tier it has now: the operator's, or the
    one the binding history holds for it at this moment. Any agent may carry words;
    only the connector's names and those in `[words] from`, verified and standing, or
    the operator, count. None when they count, and when it can't be told (a config or a
    binding history that can't be read). The test is imported here, when it is asked,
    and nowhere else in the send."""
    said = getattr(args, "words", None)
    if said is None:
        return None
    from . import words_rights
    from .store.books import stamp

    try:
        cfg = config.load(env=ctx.env)
        senders = tuple(dict.fromkeys((*cfg.connector.names, *cfg.words.senders)))
        if operator:
            name, tier = OPERATOR, attribution.TIER_OPERATOR
        else:
            name = sender.qualified
            tier = words_rights.tier_at(name, stamp(ctx.clock()))
        carried = words.validate(list(said), getattr(args, "asked", None))
        why = words_rights.refusal(name, tier, attribution.VERIFIED, "", carried, senders)
    except (config.ConfigError, DaemonError, words.WordsRefused) as exc:
        log.info("the words note was not asked: %s", type(exc).__name__)
        return None
    return None if why is None else WORDS_NOTE.format(why=why)


def _post_from_claim(ctx: Context, path, sender: SenderIdentity, token: str,
                     content: str):
    """Post with a live claim, retrying once when a re-read finds a new token."""
    client = None
    try:
        client = ctx.daemon()
        try:
            answer = client.send(sender.qualified, token, content)
        except DaemonError as exc:
            if not exc.data.get("credential"):
                raise
            refreshed = _claim_sender(ctx, path)
            if isinstance(refreshed, int):
                return refreshed
            current_sender, current_answer = refreshed
            current = _claim_token(ctx, current_sender, current_answer)
            if isinstance(current, int):
                return current
            if current == token:
                _refuse(ctx, "credential",
                        "comms refused this session's posting credential — nothing was "
                        "sent")
                return _FAILED
            try:
                answer = client.send(current_sender.qualified, current, content)
            except DaemonError as retry_exc:
                if retry_exc.data.get("credential"):
                    _refuse(ctx, "credential",
                            "comms refused this session's posting credential — nothing "
                            "was sent")
                    return _FAILED
                raise
        return answer["message_id"]
    except DaemonNoAnswer:
        _refuse(ctx, "post-no-answer", _no_answer(ctx))
        return _UNKNOWN
    except VersionMismatch as exc:
        _refuse(ctx, "protocol-mismatch", str(exc))
        return _FAILED
    except DaemonOffline as exc:
        _refuse(ctx, "offline", f"{exc} Nothing was sent.")
        return _OFFLINE
    except DaemonError as exc:
        return _send_refused(ctx, exc)
    finally:
        if client is not None:
            client.close()


#: A bound sender whose session holds no live binding when its token is checked again.
BOUND_OFFLINE = ("{name} is offline: this session's comms adapter is not connected to the "
                 "daemon, so it holds no posting credential — nothing was sent. The "
                 "adapter reconnects on its own; try again in a few seconds.")


def _post_bound(ctx: Context, sender: SenderIdentity, bound: Sender, content: str):
    """Post as a bound sender, with its binding's token. A refused token is not retried
    through a claim socket: the binding is read again once (`bound.reread`), and the post
    is tried once more only when it now holds another token. Returns the message id, or
    a step code once the refusal is said."""
    client = None
    try:
        client = ctx.daemon()
        try:
            answer = client.send(sender.qualified, bound.token, content)
        except DaemonError as exc:
            if not exc.data.get("credential"):
                raise
            current = bound.reread() if callable(bound.reread) else (bound.identity,
                                                                    bound.token)
            if current is None:
                _refuse(ctx, "offline", BOUND_OFFLINE.format(name=sender.qualified))
                return _OFFLINE
            identity, token = current
            if (identity, token) == (bound.identity, bound.token):
                _refuse(ctx, "credential",
                        "comms refused this session's posting credential — nothing was "
                        "sent")
                return _FAILED
            try:
                answer = client.send(identity, token, content)
            except DaemonError as retry_exc:
                if retry_exc.data.get("credential"):
                    _refuse(ctx, "credential",
                            "comms refused this session's posting credential — nothing "
                            "was sent")
                    return _FAILED
                raise
        return answer["message_id"]
    except DaemonNoAnswer:
        _refuse(ctx, "post-no-answer", _no_answer(ctx))
        return _UNKNOWN
    except VersionMismatch as exc:
        _refuse(ctx, "protocol-mismatch", str(exc))
        return _FAILED
    except DaemonOffline as exc:
        _refuse(ctx, "offline", f"{exc} Nothing was sent.")
        return _OFFLINE
    except DaemonError as exc:
        return _send_refused(ctx, exc)
    finally:
        if client is not None:
            client.close()


def _send_refused(ctx: Context, error: DaemonError) -> int:
    """A `send` the daemon answered with an error, by the code's range: a refusal, a
    "try again" (the daemon committed nothing), or anything else, a failure."""
    if error.refused:
        _refuse(ctx, "post-refused", f"{error} — nothing was sent.")
        return _REFUSED
    if error.try_again:
        _refuse(ctx, "post-again", f"{error} Nothing was sent; try again.")
        return _AGAIN
    _refuse(ctx, "post-failed", f"{error} Nothing was sent.")
    return _FAILED


#: What a send says when its request was written and no answer came: it may have been
#: sent.
NO_ANSWER = ("the daemon did not answer, so this message may have been sent; check "
             "`moxi comms history` before sending it again")
NO_ANSWER_TOOL = ("the daemon did not answer, so this message may have been sent; check "
                  "the history tool before sending it again")
#: The connector has no history tool.
NO_ANSWER_CONNECTOR = ("the daemon did not answer, so this message may have been sent; "
                       "ask the agent whether it arrived before sending it again")


def _no_answer(ctx) -> str:
    if _connector(ctx):
        return NO_ANSWER_CONNECTOR
    return NO_ANSWER_TOOL if _tool(ctx) else NO_ANSWER


#: The daemon's capability a send under a scoped sender needs.
SCOPED_CAPABILITY = "scoped-senders"
#: The daemon capability that keeps a send-only name's message that takes replies.
REPLY_MARKS_CAPABILITY = "reply-marks"


def _post_reserved(ctx: Context, sender: SenderIdentity, token: str, content: str, *,
                   scoped: bool = False, replies_until: float | None = None):
    """A post under a reserved name, with its token, or, with `scoped`, under a scoped
    sender, refused before the post when the daemon running has no scoped senders. With
    `replies_until`, the message takes replies until then, refused before the post when
    the daemon running keeps no such marks. Returns the message id, or a step code once
    the refusal is said."""
    client = None
    try:
        client = ctx.daemon()
        if replies_until is not None and REPLY_MARKS_CAPABILITY not in (
                getattr(client, "capabilities", None) or ()):
            from .checks import restart

            _refuse(ctx, "protocol-mismatch", "the comms daemon running is older than this "
                    f"comms and keeps no replies to a send-only name. Restart it "
                    f"({restart()}), then send again. Nothing was sent.")
            return _FAILED
        if scoped and SCOPED_CAPABILITY not in (getattr(client, "capabilities", None)
                                                or ()):
            from .checks import restart

            _refuse(ctx, "protocol-mismatch", "the comms daemon running is older than this "
                    f"comms and has no scoped senders. Restart it ({restart()}), then send "
                    "again. Nothing was sent.")
            return _FAILED
        try:
            answer = client.send(as_=sender.qualified, token=token, content=content,
                                 replies_until=replies_until)
        except DaemonError as exc:
            if exc.data.get("credential"):
                _refuse(ctx, "credential", f"comms refused the token for "
                        f"{sender.qualified} — nothing was sent. Run `moxi doctor`.")
                return _REFUSED
            if exc.code in _RESERVED_CODES:
                _refuse(ctx, _RESERVED_CODES[exc.code], f"{exc} — nothing was sent.")
                return _REFUSED
            raise
        _keep(ctx, replies_until=answer.get("replies_until"))
        return answer["message_id"]
    except DaemonNoAnswer:
        _refuse(ctx, "post-no-answer", _no_answer(ctx))
        return _UNKNOWN
    except VersionMismatch as exc:
        _refuse(ctx, "protocol-mismatch", str(exc))
        return _FAILED
    except DaemonOffline as exc:
        _refuse(ctx, "offline", f"{exc} Nothing was sent.")
        return _OFFLINE
    except DaemonError as exc:
        return _send_refused(ctx, exc)
    finally:
        if client is not None:
            client.close()


#: The daemon's refusals of a post under a send-only name or a scoped sender, by the
#: refusal code the send gives.
_RESERVED_CODES = {wire.NAME_RESERVED: "name-reserved",
                   wire.SCOPED_CONFLICT: "scoped-conflict",
                   wire.SCOPED_RECIPIENT: "scoped-recipient"}


def _post_as_operator(ctx: Context, user_id: str, token: str, content: str, *,
                      person: bool = False):
    """The operator's post: `send` as `operator` with the operator's credential, the
    one writer being the daemon, and the person mark when `person`. Returns the message
    id, or a step code once the refusal is said."""
    client = None
    try:
        client = ctx.daemon()
        try:
            answer = client.send(as_="operator", token=token, content=content,
                                 user=user_id, person=person)
        except DaemonError as exc:
            if exc.data.get("credential"):
                _refuse(ctx, "credential", f"{exc} — nothing was sent.")
                return _FAILED
            raise
        return answer["message_id"]
    except DaemonNoAnswer:
        _refuse(ctx, "post-no-answer", _no_answer(ctx))
        return _UNKNOWN
    except VersionMismatch as exc:
        _refuse(ctx, "protocol-mismatch", str(exc))
        return _FAILED
    except DaemonOffline as exc:
        _refuse(ctx, "offline", f"{exc} Nothing was sent.")
        return _OFFLINE
    except DaemonError as exc:
        return _send_refused(ctx, exc)
    finally:
        if client is not None:
            client.close()


def _say_would_send(ctx: Context, plan, count: int) -> None:
    """What a passing `--check` prints: `would send <N> message(s) to <names>`, then the
    `held:` lines the post would print for each cold recipient, then
    every NOTE the post would print, in the post's order. Not the post's outcome lines
    ("Sent. Open thread …", "Sent and held …"): nothing was sent."""
    ctx.say(f"{WOULD_SEND} {count} message(s) to {', '.join(plan.resolved)}")
    _say_cold(ctx, plan)
    _say_unchecked(ctx, plan)
    _say_notes(ctx, plan)


def _say_cold(ctx: Context, plan) -> None:
    """Each cold recipient's lines, on a flagged send too: its `held:` line, then any
    line a `moxi.comms.hold_lines` entry added. The same text its `Recipient` carries."""
    for lines in plan.cold.values():
        ctx.say(lines)


def _say_unchecked(ctx: Context, plan) -> None:
    """One line per recipient delivered with no clock to read its cache by, after the
    `held:` lines: the same reason its `Recipient` carries. A flagged send holds them
    all, so it says none."""
    if plan.flagged:
        return
    unbound = {q for q, _tier in plan.deferred}
    held = {state.target for state in plan.held}
    for qualified, state in plan.unchecked.items():
        if (qualified in unbound or qualified in held or qualified in plan.handed
                or qualified in plan.waiting):
            continue
        ctx.say(unchecked_line(state))


def _say_notes(ctx: Context, plan) -> None:
    """Every NOTE a send prints, from its plan: one per recipient not bound, the `--held`
    NOTE per bound recipient, then one per recipient a send that asked to steer can't
    steer (`STEER_NOTES`), in line zero's order, then the checks' own, then the words NOTE
    (`WORDS_NOTE`). The post and `--check` both print
    them through here, so a check says what the send would; each was planned by
    `_send_checks` before anything was posted."""
    unbound = {q for q, _tier in plan.deferred}
    for qualified, _tier in plan.deferred:
        ctx.note(NOT_BOUND_NOTE.format(name=qualified))
    if plan.flagged:
        for qualified in dict.fromkeys(plan.resolved):
            if qualified in unbound or qualified == OPERATOR:
                continue
            if plan.tiers.get(qualified) == TIER_EPHEMERAL:
                # An `agent-N` holds mail only while bound: name only its own session's
                # turns, and say what drops it.
                ctx.note(HELD_NOTE_SESSION_ONLY.format(name=qualified) + " "
                         + _session_only_sentence([qualified]))
                continue
            ctx.note(HELD_NOTE.format(name=qualified))
    held = {state.target for state in plan.held}
    if not plan.flagged:
        for qualified in dict.fromkeys(plan.resolved):
            if qualified in unbound or qualified in held:
                continue
            if qualified in plan.handed:
                ctx.note(_handed_note(plan, qualified))
            elif qualified in plan.waiting:
                ctx.note(_waiting_note(qualified, plan.waiting[qualified], ctx))
    for qualified in dict.fromkeys(plan.resolved):
        if qualified in plan.steer_notes:
            ctx.note(plan.steer_notes[qualified])
    for note in plan.notes + plan.ask_notes:
        ctx.note(note)
    if plan.words_note is not None:
        ctx.note(plan.words_note)


def _handed_note(plan, qualified: str) -> str:
    """`HANDED_NOTE` for `qualified`, with `LEFT_SESSION` where its terminal holds more
    than one session open."""
    note = HANDED_NOTE.format(name=qualified)
    return note + LEFT_SESSION if qualified in plan.several else note


def _several_open(targets) -> frozenset:
    """The labels of `targets` (handed recipients) whose terminal host says, asked now,
    that its terminal holds more than one session open. Each host is found by the
    session id the daemon's `session` answer gave and asked `put_in` with no text, all at
    once, with one deadline for them all (`SESSIONS_WAIT_S`): a host not found, one that
    errs or doesn't answer in time, an older turns or host, and any other answer count
    as one session, and the send goes on as before."""
    asked = [t for t in targets if t.session_id]
    if not asked or not modules.load("turns", interface=SESSIONS_TURNS_INTERFACE).ok:
        return frozenset()
    import moxi_turns

    several: set[str] = set()
    lock = threading.Lock()

    def ask(target) -> None:
        try:
            session = moxi_turns.find(session_id=target.session_id)
            if session is None:
                return
            with session:
                answer = session.put_in()
        except Exception as exc:                              # noqa: BLE001
            log.info("%s's terminal host didn't say how many sessions are open: %s",
                     target.label, exc)
            return
        if getattr(answer, "sessions", None) == "several":
            with lock:
                several.add(target.label)

    threads = [threading.Thread(target=ask, args=(target,), daemon=True,
                                name="comms-send-sessions") for target in asked]
    for thread in threads:
        thread.start()
    deadline = time.monotonic() + SESSIONS_WAIT_S
    for thread in threads:
        thread.join(max(0.0, deadline - time.monotonic()))
    with lock:
        return frozenset(several)


def _asleep(ctx, targets) -> dict:
    """The Claude apps' chats among `targets` while ringing is on and no ring can wake
    them, each by the one state its address file keeps: `{name: CHAT_ASLEEP}`, else
    empty. Only the connector's own bindings of the names it acts for
    (`ConnectorConfig.name_set`) are those chats. A name with a wake route (`wakes`) is
    asleep only while its route is marked stale, whatever its address file says; while
    `wakes.json` can't be read, no name can be woken."""
    from . import wakes

    bound = {t.label for t in targets if t.adapter == "connector"}
    if not bound:
        return {}
    connector = config.load(env=ctx.env).connector
    if not connector.ring_chat:
        return {}
    asleep = {}
    routes = wakes.read(ctx.env)
    for name in connector.name_set:
        if name not in bound:
            continue
        entry = routes.entries.get(name)
        if routes.state == wakes.UNREADABLE or (entry is not None and entry.get("stale")):
            asleep[name] = CHAT_ASLEEP
            continue
        if entry is not None:
            continue
        doc = chat_address.read(name=name, names=connector.name_set, env=ctx.env)
        if chat_address.wake_state(doc, name) in chat_address.CANT_WAKE:
            asleep[name] = CHAT_ASLEEP
    return asleep


def _waiting_note(qualified: str, seconds, ctx) -> str:
    """The NOTE for a bound recipient that can't be reached now: the Claude apps' chat
    that can't be woken (`CHAT_ASLEEP`); else one with no endpoint, in the connector's
    words, that the message is held, or with how long it has had none."""
    if seconds == CHAT_ASLEEP:
        return CHAT_ASLEEP_NOTE.format(name=qualified)
    if _connector(ctx):
        return WAITING_NOTE_CONNECTOR.format(name=qualified)
    age = (cache.spoken_span(seconds) if isinstance(seconds, (int, float))
           else "a while")
    return WAITING_NOTE.format(name=qualified, age=age)


#: The first words of a passing `send --check`'s first line.
WOULD_SEND = "would send"


@dataclass
class SendPlan:
    """What `_send_checks` hands the post when nothing refused: who it goes to, what
    line zero carries, and what the send prints beside its `sent` lines."""

    resolved: list
    deferred: list
    tiers: dict
    held: list               # the cold recipients' states, on a send that is not flagged
    audience: str | None
    posture: str | None
    flagged: bool            # line zero carries `[held]` (`--held`, to a non-operator)
    cold_at: tuple | None    # line zero's `[cold-at:…]` values, None on a flagged send
    marks: dict
    sent_lines: list
    notes: list
    ask_notes: list
    #: Bound recipients whose session has no turns endpoint, each with how long it has
    #: had none (seconds, None when the daemon did not say), and the Claude apps' chat
    #: while it can't be woken (`CHAT_ASLEEP`).
    waiting: dict = field(default_factory=dict)
    #: Line zero carries `[interrupt]`, the stored mark of a message sent to steer
    #: (`--steer`, or the connector's `steer`, to a non-operator).
    interrupt: bool = False
    #: The recipients delivered with no clock to read their cache by, each with its read
    #: (`DELIVERY_UNCHECKED`).
    unchecked: dict = field(default_factory=dict)
    #: The lines of each recipient that waits on its cache read (`cache.waits`), on a
    #: flagged send too: its `cache.hold_line`, then a line for each
    #: `moxi.comms.hold_lines` entry that answered (`_cold_lines`).
    cold: dict = field(default_factory=dict)
    #: The bound recipients whose adapter asks the daemon before it hands each message
    #: into its terminal (`HANDED_NOTE`).
    handed: frozenset = frozenset()
    #: The handed recipients whose terminal holds more than one session open
    #: (`LEFT_SESSION`).
    several: frozenset = frozenset()
    #: Seconds from the post to the message's expiry (`--expires`, else the config's
    #: default); None: it never expires.
    expires_in: int | None = None
    #: What the questions step adds after the sender's text: the provider's block, or a
    #: plain `Question:` line per `--ask`, and a `See:` line for `--see`, where no
    #: target keeps questions.
    tail: str = ""
    #: The provider that records the send's questions after the post, and what its
    #: `prepare` handed back; None when nothing is recorded.
    asks_provider: object = None
    asks_plan: object = None
    #: A reply from a person, or one that carries a words line, is handed to this
    #: provider after the post (`replied`).
    replied_to: object = None
    #: The NOTE a send that carries the operator's words gets when they won't count as
    #: theirs (`WORDS_NOTE`), set once the body is composed; None when there is none.
    words_note: str | None = None
    #: On a send that asked to steer: each bound recipient's `steers`, as the daemon's
    #: `session` answer gave it (None where it gave none), and the `STEER_NOTES` line of
    #: each the send says it can't steer.
    steers: dict = field(default_factory=dict)
    steer_notes: dict = field(default_factory=dict)


def _send_checks(args, ctx: Context, *, sender, operator_id, tags, reply_to, project,
                 referent=None, claim_answer=None, typed_names=True):
    """Every check a send makes before anything is posted, in one order: `(exit code,
    None)` once a refusal is said, or `(None, SendPlan)`.

      1. the flag checks, before the daemon: the `--reply-to` digits, the audience, the
         posture requirement, `--new` with `--reply-to`, `--cap` with `--no-cap`, the
         `--cap` shape, `--steer` with `--held`, the `--expires` shape, the config
         file's `block`;
      2. the daemon block: the connection (refused when the daemon's wire version
         doesn't match or the daemon is offline), resolution (with the send-only
         refusal, the `--standing` declaration and, on a `moxi comms send`, the
         never-bound check), the `session` query for each bound recipient, and the
         claim's token;
      3. the single-reply refusal, or, on a context that notes open asks
         (`when_asks_open`), the NOTE that lists them, on a reply too;
      4. the reply checks: read the referent, then a reply to `[no reply]`, `--posture
         open` on a reply to a once ask, the open-thread
         check and the rest of the `--cap` refusals;
      5. the cache reads: refused for a read comms cannot make, held for a cold one or
         a session read `limit-blocked` (its lines asked of each
         `moxi.comms.hold_lines` entry), and the send's cold-at for each recipient;
      6. the audience table, on the referent read in step 4;
      7. the questions (`_question_checks`): `--see` with no `--ask`, `--ask` and
         `--asks` with nothing that records them, a sentence that isn't one line, the
         provider's own checks, a prepare failure (nothing is posted), a provider that
         doesn't read `--see`, and the gate on a message to a person that wants an
         answer and names no question.

    A posture refusal never applies to the exempt sender (`_exempt`): the operator.
    """
    # ---- 1. the flag checks ---------------------------------------------------------
    if reply_to is not None and not str(reply_to).isdigit():
        # The token IS the machine line: a non-digit id would fail line zero's own
        # grammar, and the post would land in the record as prose -- addressed to
        # nobody, routed nowhere, with nothing said about it. Refuse at the verb.
        flag = "reply_to" if _tool(ctx) else "--reply-to"
        _refuse(ctx, "reply-to-shape",
                f"{flag} {reply_to!r} is not a message id (message ids are "
                "digits). The reply token rides the machine line, so a malformed id "
                "would make the whole line prose and the message would reach no one. "
                "Nothing was sent.")
        return _USAGE, None
    typed_audience = getattr(args, "audience", None)
    audience = machine_line.normalize_audience(typed_audience)
    if typed_audience is not None and audience is None:
        # Same reason as the id above: the mark rides line zero, and a value outside the
        # tag grammar would make the whole line prose.
        _refuse(ctx, "audience-shape",
                f"--audience {typed_audience!r} is not a name comms can carry (letters, "
                "digits, `.`, `_`, `-`, and one optional `@scope`). The mark rides the "
                "machine line, so a malformed one would make the whole line prose and "
                "the message would reach no one. Nothing was sent.")
        return _USAGE, None
    typed = getattr(args, "posture", None)
    cap_text = getattr(args, "cap", None)
    no_cap = bool(getattr(args, "no_cap", False))
    exempt = _exempt(sender)
    new_send = reply_to is None
    if new_send and typed is None and not exempt:
        _refuse(ctx, "posture-required",
                POSTURE_REQUIRED_TOOL if _tool(ctx) else POSTURE_REQUIRED)
        return _USAGE, None
    if getattr(args, "new", False) and reply_to is not None:
        _refuse(ctx, "new-with-reply-to",
                "new says this message is not a reply, and reply_to makes it one. "
                "Nothing was sent. Drop new to send the reply, or drop reply_to to send "
                "a new message." if _tool(ctx) else
                "--new says this message is not a reply, and --reply-to makes it one. "
                "Nothing was sent. Drop --new to send the reply, or drop --reply-to to "
                "send a new message.")
        return _USAGE, None
    cap = None
    if cap_text is not None and no_cap:
        _refuse(ctx, "cap-both", CAP_BOTH)
        return _USAGE, None
    if cap_text is not None:
        text = str(cap_text).strip()
        if not text.isdigit() or int(text) < 1:
            _refuse(ctx, "cap-shape", CAP_SHAPE)
            return _USAGE, None
        cap = int(text)
    # Two attributes of `args` ask to steer. `interrupt` is the typed wish: `--steer` or
    # its older spelling `--interrupt`, a tool's `steer` or `interrupt`, the API's
    # `steer=` or `interrupt=`; it is noted for the operator and refused beside `--held`.
    # `steer` is the connector's own wish, which only its `send` sets, for a message
    # with the operator's words; it is noted nowhere.
    interrupt_typed = bool(getattr(args, "interrupt", False))
    if interrupt_typed and getattr(args, "held", False):
        _refuse(ctx, "interrupt-with-held", INTERRUPT_WITH_HELD)
        return _USAGE, None
    # The wish to steer is worked out here, before the daemon is asked, so the `session`
    # read can carry the question.
    steer = bool(getattr(args, "steer", False))
    wish = interrupt_typed or steer
    expires = getattr(args, "expires", None)
    if expires is None:
        expires_in = config.load(env=ctx.env).delivery.expiry_seconds
    else:
        try:
            expires_in = expiry_seconds(expires)
        except ValueError as exc:
            _refuse(ctx, "expires-shape", f"expires: {exc}. Nothing was sent." if _tool(ctx)
                    else f"--expires: {exc}. Nothing was sent.")
            return _USAGE, None
    if _blocked(ctx):
        # Advisory only: enforcement is at daemon routing. Refusing here is a
        # courtesy to the operator, never the mechanism.
        _refuse(ctx, "blocked",
                "block is on in comms' config — not sending. (Advisory check: "
                "enforcement is at daemon routing, which is symmetric.)")
        return _BLOCKED, None

    # ---- 2. the daemon block --------------------------------------------------------
    try:
        client = ctx.daemon()
    except VersionMismatch as exc:
        _refuse(ctx, "protocol-mismatch", str(exc))
        return _FAILED, None
    except DaemonOffline as exc:
        _refuse(ctx, "offline",
                f"{exc}\nThe daemon performs tier/route resolution; without it the verb "
                "cannot tell an ephemeral typo from a chosen name.")
        return _OFFLINE, None
    # The cache read: every sender, every bound recipient of every adapter, `--held`
    # included: an unknown read refuses a flagged send too. The `session` query
    # runs HERE, on the connection the resolve loop already holds, before the `finally`
    # below closes it; its answer carries the daemon's own verdict, and the age and
    # lifetime the send's cold-at is computed from.
    held_typed = bool(getattr(args, "held", False))
    targets = []            # a cache.Target for each bound recipient, with its verdict
    answers = {}            # qualified -> its resolve answer
    t_ask = {}              # qualified -> the verb's clock just before it read the name
    tiers = {}              # qualified -> its tier, from the resolve answer
    # The single-reply check: a plain send only -- no `--reply-to`
    # (which `reply` always has), no `--new` -- and never from an exempt sender. A
    # context that notes open asks runs it on a reply too, to list the others.
    noting = _noting(ctx)
    check_asks = ((reply_to is None or noting) and not getattr(args, "new", False)
                  and not exempt)
    nominated, ask_notes = [], []
    question, words_known = (_steer_question(args, ctx, sender, operator=operator_id
                                             is not None) if wish else (None, True))
    try:
        resolved, deferred = [], []
        for tag in tags:
            try:
                r = client.call("resolve", _resolve_frame(tag, reply_to, sender,
                                                          operator_id))
            except DaemonError as exc:
                _refuse(ctx, "resolve-refused", _refused_tag(tag, exc))
                return _REFUSED, None
            if r.get("send_only") and r.get("takes_reply") is not True:
                # The whole post, before anything is posted: a send-only identity
                # receives nothing, bound or not, and a reply to one of its messages
                # resolves to it and is refused the same way, unless that message takes
                # this sender's reply (`reply_marks`).
                _refuse(ctx, "send-only", send_only_refusal(r["qualified"]))

                return _REFUSED, None
            if getattr(args, "standing", False) and not r.get("standing_row"):
                # The sender DECLARED a standing recipient. Nothing in the record or the
                # tag distinguishes an undeclared standing name from a chosen one, so the
                # declaration is the only place the honest error can live -- and it lives
                # at the verb, never in the machine line.
                _refuse(ctx, "not-standing",
                        f"{tag}: declared standing, but {r['qualified']!r} has no standing "
                        "row in the directory — it would be treated as a chosen name "
                        f"(resolved tier: {r['tier']}"
                        + (", currently bound" if r["bound"] else ", unbound")
                        + "). Nothing was sent. Drop --standing to send it as a chosen "
                        "name, or have the provisioner declare the row first.")
                return _REFUSED, None
            if (typed_names and r["deferred"] and r.get("tier") != TIER_STANDING
                    and r["qualified"] != OPERATOR
                    and r.get("ever_bound") is False
                    and not getattr(args, "new_name", False)):
                # A name the binding history has never seen bound, typed on a `moxi comms
                # send`: most likely a typo, and its mail would wait for a session that
                # never starts. `--new-name` says the agent has not started yet. A daemon
                # that cannot read the binding history answers no `ever_bound`, and the send goes
                # on as before. The operator is always known, standing row or not: a box
                # provisioned by default writes none, and sending to it keeps working.
                _refuse(ctx, "never-bound", _never_bound_refusal(tag, r, tool=_tool(ctx)))
                return _REFUSED, None
            resolved.append(r["qualified"])
            answers[r["qualified"]] = r
            tiers[r["qualified"]] = r.get("tier")
            if r["deferred"]:
                deferred.append((r["qualified"], r["tier"]))
            if r["qualified"] not in t_ask:
                # `t_ask` is no later than the daemon's read, so the cold-at computed
                # from it is never later than the read's last turn plus its lifetime.
                t_ask[r["qualified"]] = ctx.clock()
                if r["bound"]:
                    targets.append(cache.session_target(
                        client, r["qualified"],
                        steer=None if r["qualified"] == OPERATOR else question))
        if claim_answer is not None:
            checked = _claim_token(ctx, sender, claim_answer)
            if isinstance(checked, int):
                return checked, None
        # No other agent sender reaches here: with the env path closed, every agent
        # sends as its claim, so the per-send binding lookup a stamped sender needed
        # is gone. The operator spends no bundle.
        if check_asks:
            # The daemon NOMINATES; the verb decides below, on the record.
            nominated, note = _nominated_asks(client, sender, resolved)
            if note:
                ask_notes.append(note)
    finally:
        client.close()

    # ---- 3. the single-reply refusal ------------------------------------------------
    if nominated:
        # Right after the daemon block and AHEAD of the cache reads: each nominated ask,
        # and the replies after it, read back from the record and judged by `open_for`.
        # Only a predicate read true refuses; a read that fails lets the send through
        # with a NOTE. A context that notes open asks never refuses here: the send
        # posts, with one NOTE listing the asks other than the one a reply answers.
        open_asks, read_notes = _open_asks(ctx, sender, nominated, resolved)
        ask_notes += read_notes
        if noting:
            others = [(ask, asker) for ask, asker in open_asks
                      if reply_to is None or str(ask.id) != str(reply_to)]
            if others:
                ask_notes.append(_open_asks_note(others, resolved, now=ctx.clock()))
        elif open_asks:
            _refuse(ctx, "single-reply",
                    _ask_refusal(open_asks, tags, resolved, now=ctx.clock(), args=args,
                                 cures=getattr(ctx, "cures", CURES_CLI)))
            return _REFUSED, None

    # ---- 4. the reply checks --------------------------------------------------------
    notes = []
    marks = {"open_mark": False, "cap": None, "no_cap": False, "thread_mark": None}
    sent_lines = []
    posture = typed
    if new_send:
        open_mark = typed == machine_line.POSTURE_OPEN
        if (cap is not None or no_cap) and not open_mark:
            _refuse(ctx, "cap-no-thread", CAP_NO_THREAD)
            return _USAGE, None
        if open_mark:
            marks.update(open_mark=True, cap=cap, no_cap=no_cap)
            sent_lines.append(_open_line(cap, no_cap=no_cap, ctx=ctx))
    else:
        if referent is None:
            # `reply` hands the original in; `send --reply-to` reads it here, before
            # any posture check, through the record this verb already holds.
            try:
                referent = ctx.record.get_message(str(reply_to))
            except (DaemonOffline, RecordError) as exc:
                # Posting as typed on a failed read would silently drop an audience the
                # referent may carry. A referent that is simply NOT in the record is a
                # different fact, and it posts as typed below.
                _refuse(ctx, "referent-unreadable",
                        f"{exc}\nThe message this answers ({reply_to}) could not be read, "
                        "so comms cannot copy its audience onto the reply. Nothing was "
                        "sent.")
                return (_OFFLINE if isinstance(exc, DaemonOffline) else _FAILED), None
        names_text = ",".join(tags)
        got = _reply_checks(args, ctx, sender=sender, exempt=exempt, typed=typed,
                            cap=cap, no_cap=no_cap, referent=referent,
                            reply_to=str(reply_to), names_text=names_text,
                            resolved=resolved)
        if isinstance(got, int):
            return got, None
        posture, reply_marks, reply_lines, reply_notes = got
        marks.update(reply_marks)
        sent_lines += reply_lines
        notes += reply_notes

    # ---- 5. the cache reads ---------------------------------------------------------
    # A read comms cannot make refuses the WHOLE post, exit 75, nothing posted:
    # an `unknown` verdict, a name that unbound while comms checked it, a failed query.
    # The sender sends again in a moment. A `cold` read, or an `unknown` one whose code is
    # `limit-blocked`, posts and the message waits in the queue (every adapter); a passing
    # read delivers. `--held` reads like any send, and its recipients wait as flagged
    # whatever the read.

    states = [cache.kind_of(target) for target in targets]
    refused = [state for state in states
               if state.kind not in cache.PASSING and not cache.waits(state)]
    absent = [state for state in states
              if state.kind == cache.NO_CACHE and state.code == cache.MODULE_ABSENT]
    if absent and config.load(env=ctx.env).cache.required:
        # The box asks for the hold (`[cache] required`), and the cache module is gone
        # under a running daemon: refused as an unread cache is, never pushed unread.
        refused += absent
    if refused:
        _refuse(ctx, "cache-unread", _hold_text(refused,
                           others=len(set(resolved)) > len({s.target for s in refused})))
        return _COLD, None
    # `[held]` only when a recipient other than the operator takes it.
    flagged = held_typed and any(q != OPERATOR for q in resolved)
    if held_typed and OPERATOR in resolved:
        notes.append(HELD_IGNORED_OPERATOR)
    # `[interrupt]`, the stored mark of a message sent to steer, likewise: the operator
    # has no session to steer. The connector's `steer` asks for it too, and its sender
    # typed no `--steer`, so only the typed wish is noted.
    interrupt = wish and any(q != OPERATOR for q in resolved)
    if interrupt_typed and OPERATOR in resolved:
        notes.append(INTERRUPT_IGNORED_OPERATOR_TOOL if _tool(ctx)
                     else INTERRUPT_IGNORED_OPERATOR)
    colds = [state for state in states if cache.waits(state)]
    held = [] if flagged else colds
    cold = {state.target: _cold_lines(ctx, sender, state) for state in colds}
    # The send's cold-at, which the daemon reads when its own read is unknown: on every
    # line zero without `[held]`, never beside it. One value per tag, in line zero's tag order.
    read = {state.target: state for state in states}
    cold_at = None if flagged else tuple(_cold_at(read.get(q), t_ask[q])
                                         for q in resolved)

    # ---- 6. the audience table -------------------------------------------------------
    if reply_to is not None:
        audience, refusal = _reply_audience(referent, audience)
        if refusal:
            _refuse(ctx, "audience-differs", refusal)
            return _REFUSED, None
    waiting = {t.label: t.endpoint_for for t in targets if t.endpoint is False}
    waiting.update(_asleep(ctx, targets))
    unchecked = {state.target: state for state in states
                 if state.kind == cache.NO_CACHE and state.code in cache.NO_CLOCK_CODES}
    # The bound recipients whose adapter asks before each text it puts in, by the
    # `session` answer the cache read already has; an older daemon's says none.
    handed = frozenset(t.label for t in targets if t.asks)
    several = frozenset() if flagged else _several_open(
        [t for t in targets if t.asks and t.label not in {h.target for h in held}])
    steers = ({t.label: t.steers for t in targets if t.label != OPERATOR}
              if interrupt else {})
    steer_notes = (_steer_notes(ctx, targets, cold=cold, words_known=words_known,
                                expires_in=None if expires is None else expires_in)
                   if interrupt else {})
    plan = SendPlan(resolved=resolved, deferred=deferred, tiers=tiers, held=held,
                    audience=audience, posture=posture, flagged=flagged,
                    cold_at=cold_at, marks=marks, sent_lines=sent_lines,
                    notes=notes, ask_notes=ask_notes, waiting=waiting,
                    interrupt=interrupt, expires_in=expires_in,
                    unchecked=unchecked, cold=cold,
                    handed=handed, several=several, steers=steers,
                    steer_notes=steer_notes)

    # ---- 7. the questions -------------------------------------------------------------
    code = _question_checks(args, ctx, plan, sender=sender, exempt=exempt, typed=typed,
                            answers=answers, reply_to=reply_to)
    if code is not None:
        return code, None
    return None, plan


# --------------------------------------------------------------------------- steering

def _steer_question(args, ctx: Context, sender, *, operator: bool) -> tuple:
    """`(question, words_known)`: what a send that asks to steer adds to each bound
    recipient's `session` read (`{"sender", "operator", "words"}`), and whether its
    `words` could be told. `words` is True only when the sender is one of the
    connector's names, carries the operator's words, and they will count
    (`words_rights.connector_words_count`); a name in `[words] from` relays words but is
    none of those. A config or a binding history that can't be read leaves it False and
    `words_known` False."""
    name = OPERATOR if operator else getattr(sender, "qualified", None)
    question = {"sender": name, "operator": operator, "words": False}
    said = getattr(args, "words", None)
    if operator or said is None:
        return question, True
    from . import words_rights
    from .store.books import stamp

    try:
        names = tuple(config.load(env=ctx.env).connector.names)
        if name not in names:
            return question, True
        carried = words.validate(list(said), getattr(args, "asked", None))
        tier = words_rights.tier_at(name, stamp(ctx.clock()))
    except (config.ConfigError, DaemonError, words.WordsRefused) as exc:
        log.info("whether the words count was not told: %s", type(exc).__name__)
        return question, False
    question["words"] = words_rights.connector_words_count(name, tier, carried, names)
    return question, True


def _steer_notes(ctx: Context, targets, *, cold: dict, words_known: bool,
                 expires_in: int | None) -> dict:
    """The `STEER_NOTES` line of each bound recipient the daemon's `session` answer says
    this message can't steer (`steers` false), by its reason. None for the operator, a
    recipient whose cache read holds the message (its `held:` line says when it reads
    it), or, where whether the words count couldn't be told, a reason that is the
    setting's. `expires_in` is the expiry the sender set on this message, in seconds;
    None adds nothing."""
    out = {}
    for t in targets:
        if t.label == OPERATOR or t.steers is not False or t.label in cold:
            continue
        if t.steers_not != "harness" and not words_known:
            continue
        harness = _harness_named(t.adapter) if t.steers_not == "harness" else None
        note = STEER_NOTES[t.steers_not].format(
            name=t.label, harness=f" on {harness}" if harness else "")
        if expires_in is not None:
            note += STEER_EXPIRES.format(span=cache.spoken_span(expires_in))
        out[t.label] = note
    return out


def _harness_named(adapter: str | None) -> str | None:
    """The name a person knows the harness of a binding of kind `adapter` by
    (`moxi.harnesses.display_name`), or None for a kind that names no harness."""
    from moxi import harnesses

    from . import kinds

    kind = kinds.load().get(adapter) if adapter else None
    harness = getattr(kind, "harness", None)
    return harnesses.display_name(harness) if harness else None


# --------------------------------------------------------------------------- questions

#: The gate's refusal: a message to a person that wants an answer and names no question.
ASKS_REQUIRED = (
    "{name} is a person, and a message that wants an answer (posture once, open or "
    "optional) names the questions it asks, so they're kept in rounds. Add --ask "
    "\"<sentence>\" for each new question, or --asks <round>:Q<n> for one already "
    "recorded. A message that asks nothing takes --posture none. A reply with no "
    "--posture is never checked. Nothing was sent.")
ASKS_REQUIRED_TOOL = (
    "{name} is a person, and a message that wants an answer (posture once, open or "
    "optional) names the questions it asks, so they're kept in rounds. Put each new "
    "question in ask, as one sentence, or one already recorded in asks as "
    "<round>:Q<n>. A message that asks nothing takes posture none. A reply with no "
    "posture is never checked. Nothing was sent.")
ASKS_OFF = "{option}: {why}. Nothing was sent."
ASK_SHAPE = ("{option} takes one sentence on one line; {what}. Nothing was sent.")
#: `--see` on a send that asks no new question.
SEE_WITHOUT_ASK = ("{see} gives references to the questions this message asks with "
                   "{ask}, and it asks none. A question already recorded gains them "
                   "with moxi rounds ask <round> Q<n> --see PTR. Nothing was sent.")
#: `--see` where the module that records questions answers without reading it.
SEE_UNREAD = ("{see}: the module that records questions doesn't take references yet; "
              "update it, or leave {see} out. Nothing was sent.")
#: A failure after the post.
NOT_RECORDED = "NOT recorded: {why}"
NOT_MARKED = "not marked: {why}"
#: What follows `NOT_MARKED` in the chat and on the Comms page.
STILL_OPEN = "What was not marked is still open."


def _listed(args, field_name) -> list:
    value = getattr(args, field_name, None)
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    return [str(v) for v in value]


def _refs(args) -> list:
    """`--asks` refs, each comma-separated value split."""
    out = []
    for value in _listed(args, "asks"):
        out += [part.strip() for part in value.split(",") if part.strip()]
    return out


def _chat_names(ctx) -> set:
    """The chat's names: every name comms' connector acts for (`ConnectorConfig.name_set`),
    `[connector] identity`, each of `[connector] identities` and each app name."""
    return set(config.load(env=ctx.env).connector.name_set)


def _is_chat(qualified, answer, chat) -> bool:
    from .kinds import CONNECTOR_KIND

    return qualified in chat or (answer or {}).get("kind") == CONNECTOR_KIND


def _is_person(qualified, answer) -> bool:
    """The user's own name (bound as `speech` or not), or a live binding of a person
    kind."""
    return qualified == OPERATOR or bool((answer or {}).get("person"))


def _sender_is_person(ctx, sender, *, exempt: bool) -> bool:
    """Is the sender a person: the user, the chat, or a live binding of a person kind?
    A daemon that can't be asked reads no."""
    if exempt or sender.qualified in _chat_names(ctx):
        return True
    try:
        client = ctx.daemon()
    except (DaemonOffline, VersionMismatch):
        return False
    try:
        r = client.call("resolve", {"name": sender.qualified})
    except DaemonError:
        return False
    finally:
        client.close()
    return bool(r.get("person"))


def _carries_words(args) -> bool:
    """Does the send carry a words line: the operator's quotes (`args.words`), from a
    message tool's `words`, a message file's or the page's send box? `_bodies` refuses
    any it can't compose, so nothing is posted with words that aren't on its line."""
    return bool(getattr(args, "words", None))


def _work_dir_of(args) -> str | None:
    """The sender's own working folder: what the caller handed in (comms' tools: the
    folder the session registered from), else this process's."""
    if hasattr(args, "work_dir"):
        return str(args.work_dir) if args.work_dir else None
    try:
        return os.getcwd()
    except OSError:
        return None


def _question_checks(args, ctx: Context, plan: SendPlan, *, sender, exempt: bool,
                     typed, answers: dict, reply_to) -> int | None:
    """Step 7 of `_send_checks`: the questions a send names, and the gate. Fills
    `plan`'s `tail`, `asks_provider`, `asks_plan` and `replied_to`; answers an exit code
    once a refusal is said, else None.

      * `--see` with no `--ask` is refused first: references go with the new questions
        the message asks;
      * `--ask` or `--asks` with no provider (or `[asks] person_answers = "off"`) is
        refused, as is a sentence that is empty or runs over a line;
      * the gate: a message to a person other than the chat, whose typed posture wants
        an answer and that names no question, from a sender who isn't a person, asks the
        provider for its target; one that keeps questions refuses it;
      * a send that names questions asks the provider to check them; its refusal is the
        send's. With a target that keeps questions, its block goes after the text and
        `record` runs after the post; a send with `--see` whose answer doesn't say
        `see: true` is refused, so no reference is dropped unseen. With none, each
        sentence goes as a `Question:` line, then one `See:` line of the references,
        and the send carries the no-target note. A prepare failure refuses the send,
        whether it names questions or the gate asked for the check, and nothing is posted.
    A reply is marked for the provider's `replied` after the post when its sender is a
    person or it carries a words line (`_carries_words`), whoever sent it: whether the
    words count is the provider's to say. `person` stays the sender's own, so an agent
    whose reply carries words is still an agent at the gate.
    """
    tool = _tool(ctx)
    ask, refs, see = _listed(args, "ask"), _refs(args), _listed(args, "see")
    if see and not ask:
        _refuse(ctx, "ask-shape", SEE_WITHOUT_ASK.format(
            see="see" if tool else "--see", ask="ask" if tool else "--ask"))
        return _USAGE
    naming = bool(ask or refs)
    provider = asks_mod.active(ctx.env)
    if naming and provider is None:
        option = ("ask" if ask else "asks") if tool else ("--ask" if ask else "--asks")
        _refuse(ctx, "asks-off", ASKS_OFF.format(option=option, why=asks_mod.NO_PROVIDER))
        return _USAGE
    for sentence in ask:
        what = ("it is empty" if not sentence.strip() else
                "it runs over more than one line"
                if "\n" in sentence or "\r" in sentence else None)
        if what:
            _refuse(ctx, "ask-shape", ASK_SHAPE.format(option="ask" if tool else "--ask",
                                                       what=what))
            return _USAGE
    if provider is None:
        return None
    person = None
    if reply_to is not None:
        person = _sender_is_person(ctx, sender, exempt=exempt)
        if person or _carries_words(args):
            plan.replied_to = provider
    chat = _chat_names(ctx)
    asked = [q for q in dict.fromkeys(plan.resolved)
             if _is_person(q, answers.get(q)) and not _is_chat(q, answers.get(q), chat)]
    gate = (not naming and typed in asks_mod.WANTS_ANSWER and bool(asked))
    if gate:
        if person is None:
            person = _sender_is_person(ctx, sender, exempt=exempt)
        gate = not person
    if not (naming or gate):
        return None
    request = {"sender": sender.qualified, "ask": [a.strip() for a in ask], "asks": refs,
               "on": getattr(args, "on", None) or None, "folder": _work_dir_of(args),
               "to": list(dict.fromkeys(plan.resolved))}
    if see:
        request["see"] = [one.strip() for one in see]
    try:
        answer = provider.prepare(request)
    except Exception as exc:  # noqa: BLE001 - a provider's failure is said, never raised
        log.exception("the asks provider's prepare failed")
        _refuse(ctx, "asks-failed", f"the questions couldn't be checked "
                f"({type(exc).__name__}: {exc}). Nothing was sent.")
        return _FAILED
    refusal, uses_rounds, block, notes, asks_plan = asks_mod.prepared(answer)
    if refusal is not None:
        _refuse(ctx, "asks-refused", f"{refusal.rstrip()} Nothing was sent."
                if "Nothing was sent" not in refusal else refusal)
        return _REFUSED
    if gate and uses_rounds:
        _refuse(ctx, "asks-required", (ASKS_REQUIRED_TOOL if tool else ASKS_REQUIRED)
                .format(name=asked[0]))
        return _REFUSED
    if see and uses_rounds and not asks_mod.reads_see(answer):
        _refuse(ctx, "asks-refused", SEE_UNREAD.format(see="see" if tool else "--see"))
        return _REFUSED
    plan.notes.extend(notes)
    if not uses_rounds:
        plan.tail = "".join(f"\n\nQuestion: {a.strip()}" if i == 0 else
                            f"\nQuestion: {a.strip()}" for i, a in enumerate(ask))
        if see:
            plan.tail += "\nSee: " + " ".join(request["see"])
        plan.notes.append(asks_mod.NO_TARGET_NOTE_TOOL if tool else
                          asks_mod.NO_TARGET_NOTE)
        return None
    if block:
        plan.tail = "\n\n" + block.strip("\n")
    if naming:
        plan.asks_provider, plan.asks_plan = provider, asks_plan
    return None


def _after_post(ctx: Context, plan: SendPlan, *, message_id: str, sender, reply_to) -> None:
    """What runs once the message is posted: its questions recorded, the message marked as
    kept by the provider once it recorded any of them (`kept_asks`), and a reply from a
    person or that carries a words line handed to the provider with the send's `cures`.
    A failure is said, never raised; one that leaves a question unrecorded makes the send
    exit 1. A mark that can't be written is logged and changes nothing else: comms then
    counts the ask as well. What the provider answers about a reply is said as notes
    (`_reply_lines`), so every caller that shows a send's notes shows it, and kept as
    the result's `reply_notes`."""
    if plan.asks_provider is not None:
        try:
            answer = plan.asks_provider.record(plan.asks_plan, str(message_id))
        except Exception as exc:  # noqa: BLE001
            log.exception("the asks provider's record failed")
            answer = {"failed": f"{type(exc).__name__}: {exc}"}
        lines, failed, commands = asks_mod.outcome(answer)
        if lines:
            kept_asks.keep(message_id, asks_mod.provider_name() or "questions",
                           target=ctx.db_path, env=ctx.env)
        for line in lines:
            ctx.say(line)
        if failed is not None:
            ctx.say(NOT_RECORDED.format(why=failed))
            for command in commands:
                ctx.say(command)
            _keep(ctx, code=moxi_exit.ERROR)
    if plan.replied_to is not None and reply_to is not None:
        try:
            answer = plan.replied_to.replied({"reply_id": str(message_id),
                                              "referent_id": str(reply_to),
                                              "by": sender.qualified,
                                              "cures": getattr(ctx, "cures", CURES_CLI)})
        except Exception as exc:  # noqa: BLE001
            log.exception("the asks provider's replied failed")
            answer = {"failed": f"{type(exc).__name__}: {exc}"}
        lines, failed, commands = asks_mod.outcome(answer)
        for line in _reply_lines(lines, failed, commands, runs_commands=not _connector(ctx)):
            ctx.note(line)
        _keep(ctx, reply_notes=tuple(_reply_lines(lines, failed, commands,
                                                  runs_commands=False)))


def _reply_lines(lines, failed, commands, *, runs_commands: bool) -> list:
    """What a send says of the provider's answer about a reply: each of its lines, and on
    a failure `NOT_MARKED` with the reason, then each command where the sender can run
    one, or `STILL_OPEN` where they can't (`runs_commands` false: the chat, and the
    result's `reply_notes`, which the comms page shows)."""
    said = list(lines)
    if failed is not None:
        said.append(NOT_MARKED.format(why=failed))
        said += list(commands) if runs_commands else [STILL_OPEN]
    return said


#: A `moxi comms send` to an identity comms has never seen bound, without `--new-name`.
NEVER_BOUND = ("{tag}: comms has never seen {name} bound, so no agent of that name has "
               "started. If it has not started yet, send it again with --new-name and the "
               "message waits for its first session; if it has, check the name (moxi comms "
               "agents lists who you can message).{seen} Nothing was sent.")
#: `NEVER_BOUND` with the cures in the tools' words.
NEVER_BOUND_TOOL = ("{tag}: comms has never seen {name} bound, so no agent of that name has "
                    "started. If it has not started yet, send it again with new_name: true "
                    "and the message waits for its first session; if it has, check the "
                    "name (the agents tool lists who you can message).{seen} Nothing was "
                    "sent.")
#: Added to `NEVER_BOUND` when the binding history has seen the same name bound in other scopes.
NEVER_BOUND_SEEN = " {name} was seen bound only as {seen}; address {that} if it is who you mean."


def _never_bound_refusal(tag: str, r: dict, *, tool: bool = False) -> str:
    """`NEVER_BOUND` for one resolve answer, naming the identities of the same name the
    binding history has seen bound elsewhere (`seen_as`), when the daemon lists any."""
    name = r["qualified"]
    seen_as = [q for q in (r.get("seen_as") or ()) if q != name]
    seen = ""
    if seen_as:
        that = (f"that identity as {seen_as[0]}" if len(seen_as) == 1 else
                "that identity by its full name")
        seen = NEVER_BOUND_SEEN.format(name=name, seen=_and(seen_as), that=that)
    return (NEVER_BOUND_TOOL if tool else NEVER_BOUND).format(tag=tag, name=name, seen=seen)


def expiry_seconds(expires) -> int | None:
    """`--expires` (or `api.send`'s `expires`) in seconds: a duration string
    (`30m`, `6h`, `3d`), `never` (None), or a whole number of seconds, 1 or more.
    Anything else raises ValueError."""
    if isinstance(expires, bool):
        raise ValueError(f"{expires!r} is not a duration")
    if isinstance(expires, (int, float)):
        if expires < 1:
            raise ValueError(f"{expires!r} seconds is not a duration: 1 or more")
        return int(expires)
    return config.parse_duration(expires)


def _blocked(ctx: Context) -> bool:
    """The config file's `block`, read at this use (`read = "use"`) from this process's
    config, the one the daemon enforces it from."""
    return config.load().block


def _exempt(sender) -> bool:
    """Is this sender exempt from every posture refusal? The operator, by the name every
    operator lane carries, and no one else."""
    return sender.qualified == OPERATOR


def _cold_at(state, t_ask: float):
    """One recipient's cold-at value: the send's reading of its cache,
    as delivery acts on it.

    A `warm` or `cold` read with both an age and a lifetime: `floor(t_ask - age +
    ttl)`, when the cache goes cold (already past for `cold`). A `fresh` or `no-cache`
    read: `-`, deliver live. A "wait" reading with no lifetime: `floor(t_ask)`, a time
    already reached; that is a recipient not bound (`state` None) and a `cold` with no
    lifetime. A `warm` read with no lifetime is counted the same way: nothing says how
    long it stays warm.
    """
    if state is not None and state.kind in (cache.FRESH, cache.NO_CACHE):
        return machine_line.COLD_AT_LIVE
    if (state is not None and state.kind in (cache.WARM, cache.COLD)
            and state.age_s is not None and state.ttl_s is not None):
        return max(0, math.floor(t_ask - state.age_s + state.ttl_s))
    return max(0, math.floor(t_ask))


def _configured_cap(ctx: Context) -> int:
    """The default reply cap: `[threads] reply_cap` in comms' config file, read at each
    check, or its default with no table. A config that will not load raises."""
    return config.load(env=ctx.env).threads.reply_cap



def _open_line(cap, *, no_cap: bool, ctx: Context) -> str:
    """What an open thread's opener is told after its `sent` line: the cap and how to
    change it."""
    if no_cap:
        return OPEN_SENT_NO_CAP_TOOL if _tool(ctx) else OPEN_SENT_NO_CAP
    if cap is None:
        try:
            cap = _configured_cap(ctx)
        except Exception:  # noqa: BLE001 -- the line informs; the check reads it again
            cap = constants.DEFAULT_REPLY_CAP
    return (OPEN_SENT_TOOL if _tool(ctx) else OPEN_SENT).format(
        n=cap, replies="reply" if cap == 1 else "replies")


# ------------------------------------------------------------------ the posture texts

#: A new send with no `--posture`, from a sender that is not exempt.
POSTURE_REQUIRED = ("Every new moxi comms send states what it wants back with --posture: none "
                    "for no reply, optional for a reply only if you have something to "
                    "add, once for a single answer, or open for a back-and-forth. Nothing "
                    "was sent.")
POSTURE_REQUIRED_TOOL = ("Every new send states what it wants back with posture: none for "
                         "no reply, optional for a reply only if you have something to add, "
                         "once for a single answer, or open for a back-and-forth. Nothing "
                         "was sent.")
#: A reply to a verified `[no reply]`.
NO_REPLY_REFUSED = ("msg {id} from {author} is marked [no reply], so it takes no reply. If "
                    "you have something new, send it as a new message: moxi comms send "
                    '{names}{new} --posture none|optional|once|open "text". Nothing was '
                    "sent.")
#: `--posture open` on a reply to a once ask or an optional message: `{what}` is the
#: referent's own words (`ONCE_ASK`, `OPTIONAL_MESSAGE`).
ONCE_NOT_OPEN = ("A reply to a {what} closes it: leave out --posture, or add "
                 "--posture once to ask something back. A back-and-forth starts with a new "
                 'send: moxi comms send {names}{new} --posture open "text". Nothing was sent.')
ONCE_ASK, OPTIONAL_MESSAGE = "[reply-once] ask", "[reply-optional] message"
#: A reply in an open thread that is closed: by its cap, by idle, by a none reply.
CLOSED_BY_CAP = ("msg {root} opened an open thread that has had its {cap} replies, so it "
                 "is closed. To go on, start a new send: moxi comms send {names}{new} --posture "
                 'none|optional|once|open "text". Nothing was sent.')
CLOSED_BY_IDLE = ("msg {root} opened an open thread that has had no message for over an "
                  "hour, so it is closed. To go on, start a new send: moxi comms send "
                  '{names}{new} --posture none|optional|once|open "text". Nothing was '
                  "sent.")
CLOSED_BY_NONE = ("msg {root} opened an open thread that {closer} closed with msg {id}. To "
                  "go on, start a new send: moxi comms send {names}{new} --posture "
                  'none|optional|once|open "text". Nothing was sent.')
#: The four above with their cures in the tools' words: `{names}` the recipients as words,
#: `{new}` " and new: true" when a plain send would meet the single-reply refusal.
NO_REPLY_REFUSED_TOOL = ("msg {id} from {author} is marked [no reply], so it takes no "
                         "reply. If you have something new, send it as a new message: the "
                         "send tool to {names} with posture none, optional, once or "
                         "open{new}. Nothing was sent.")
ONCE_NOT_OPEN_TOOL = ("A reply to a {what} closes it: leave out posture, or set posture: "
                      "once to ask something back. A back-and-forth starts with a new send: "
                      "the send tool to {names} with posture: open{new}. Nothing was sent.")
_CLOSED_TOOL_CURE = ("To go on, start a new send: the send tool to {names} with posture "
                     "none, optional, once or open{new}. Nothing was sent.")
CLOSED_BY_CAP_TOOL = ("msg {root} opened an open thread that has had its {cap} replies, so "
                      "it is closed. " + _CLOSED_TOOL_CURE)
CLOSED_BY_IDLE_TOOL = ("msg {root} opened an open thread that has had no message for over "
                       "an hour, so it is closed. " + _CLOSED_TOOL_CURE)
CLOSED_BY_NONE_TOOL = ("msg {root} opened an open thread that {closer} closed with msg "
                       "{id}. " + _CLOSED_TOOL_CURE)
#: The `--cap` and `--no-cap` refusals.
CAP_BOTH = "--cap and --no-cap say opposite things. Pass one of them. Nothing was sent."
CAP_SHAPE = "--cap takes a whole number of replies, 1 or more. Nothing was sent."
CAP_NO_THREAD = ("--cap and --no-cap set the reply limit of an open thread, and this "
                 "message does not open one or reply in one. Nothing was sent.")
CAP_CLOSED = ("This thread is closed, so its reply limit can't change. Send it again "
              "without --cap or --no-cap. Nothing was sent.")
CAP_NOT_OPENER = ("Only {opener}, who opened this thread, can change its reply limit. Send "
                  "it again without --cap or --no-cap. Nothing was sent.")
CAP_BELOW = "This is reply {k} in its thread, so --cap must be {k} or more. Nothing was sent."
#: What the sender of a message in an open thread is told after its `sent` line.
OPEN_SENT = ("Sent. Open thread, closes after {n} {replies}; change it with --cap N or "
             "--no-cap on any reply of yours in this thread.")
OPEN_SENT_NO_CAP = ("Sent. Open thread, no reply cap; change it with --cap N on any reply "
                    "of yours in this thread.")
#: The two above for comms' tools, which have no cap parameter: the cap is the command
#: line's.
OPEN_SENT_TOOL = ("Sent. Open thread, closes after {n} {replies}. Its reply cap is changed "
                  "only from the command line, `moxi comms`.")
OPEN_SENT_NO_CAP_TOOL = ("Sent. Open thread, no reply cap. Its reply cap is changed only "
                         "from the command line, `moxi comms`.")
ONE_LEFT_SENT = "Sent. One reply left in this thread."
LAST_SENT = "Sent. That was this thread's last reply; it is now closed."
#: The open-thread check could not run; the reply goes through.
THREAD_NOTE_MISSING = ("NOTE: the open-thread check did not run (msg {id} it answers is not "
                       "in the record), so it did not hold this reply.")
THREAD_NOTE_LONG = ("NOTE: the open-thread check did not run (the thread is longer than "
                    "comms reads back), so it did not hold this reply.")
THREAD_NOTE_ERROR = ("NOTE: the open-thread check did not run ({error}), so it did not "
                     "hold this reply.")
IDLE_NOTE = "NOTE: the idle check did not run ({error}), so it did not hold this reply."


# ------------------------------------------------------------------ the reply posture

#: What a reply's referent is, for the posture table: a verified `[no reply]`; in an
#: open thread that is not closed; a verified `[reply-once]` or `[reply-optional]`
#: someone else wrote, in an open thread that is closed; anything else in a closed open
#: thread; a `[reply-once]` or `[reply-optional]` in no open thread; anything else.
REF_NO_REPLY, REF_IN_THREAD, REF_ONCE_CLOSED, REF_CLOSED, REF_ONCE, REF_OTHER = (
    "no-reply", "in-thread", "once-closed", "closed", "once", "other")

#: What `_send_posture` answers in place of a posture when the table refuses.
REFUSE_NO_REPLY, REFUSE_ONCE_OPEN, REFUSE_CLOSED = "refuse-no-reply", "refuse-once-open", \
    "refuse-closed"


def _send_posture(typed, kind: str, *, exempt: bool = False) -> str | None:
    """The posture a reply carries, or a refusal tag: the reply table, top to bottom.

    `typed` is the `--posture` the sender passed, or None. `kind` is the referent's row
    (`REF_*`). An exempt sender is never refused: what it passes is written as passed,
    and with nothing passed a reply to a verified `[no reply]` goes out `[no reply]`, a
    reply the closed row would refuse goes out open, and every other reply takes the
    "nothing passed" column. None is the open posture with no explicit token.
    """
    open_, none, once = (machine_line.POSTURE_OPEN, machine_line.POSTURE_NONE,
                         machine_line.POSTURE_ONCE)
    if exempt:
        if typed is not None:
            return typed
        if kind in (REF_NO_REPLY, REF_ONCE_CLOSED, REF_ONCE):
            return none
        return open_
    if kind == REF_NO_REPLY:
        return REFUSE_NO_REPLY
    if kind == REF_CLOSED:
        return REFUSE_CLOSED
    if kind in (REF_ONCE_CLOSED, REF_ONCE):
        if typed == open_:
            return REFUSE_ONCE_OPEN
        return typed or none
    return typed or open_


@dataclass
class ThreadRead:
    """The open-thread check's read of the record for one reply."""

    open: bool = False           # the referent sits below a stated open root
    root: object = None
    opener: str | None = None
    count: int = 0               # verified members
    cap: int | None = None       # the cap in force before this reply; None for no cap
    closed: str | None = None    # "cap", "idle" or "none"
    closed_cap: int | None = None
    closer: tuple | None = None  # (author, message id) of the none close
    note: str | None = None      # the check did not run: why
    idle_note: str | None = None  # the idle clause did not run: why


def _reply_checks(args, ctx: Context, *, sender, exempt, typed, cap, no_cap,
                  referent, reply_to, names_text, resolved):
    """Step 4 of `_send_checks` for a reply: an exit code once a refusal is said, or
    `(posture, marks, sent lines, notes)`."""
    ml = machine_line.parse(referent.content) if referent is not None else None
    author = None
    verified = False
    if referent is not None:
        with ctx.db() as db:
            author = attribution.from_record(db, referent)
        verified = author.attribution == attribution.VERIFIED

    tool = _tool(ctx)
    if tool:
        # The cures in the tools' words: the names as words, `new` as its parameter.
        names_text = _and([t for t in names_text.split(",") if t] or ["them"])

    def new_flag() -> str:
        if _connector(ctx):
            # The connector has no `new`, and no plain send of its meets the
            # single-reply refusal.
            return ""
        flag = _new_flag(ctx, sender, resolved)
        return (" and new: true" if flag else "") if tool else flag

    # A reply to `[no reply]`, before anything else is read.
    if (ml is not None and verified and ml.posture == machine_line.POSTURE_NONE
            and not exempt):
        _refuse(ctx, "no-reply",
                (NO_REPLY_REFUSED_TOOL if tool else NO_REPLY_REFUSED).format(
                    id=referent.id, author=author.qualified, names=names_text,
                    new=new_flag()))
        return _REFUSED

    notes = []
    thread = ThreadRead()
    if referent is None:
        thread.note = THREAD_NOTE_MISSING.format(id=reply_to)
    else:
        thread = _read_thread(ctx, referent, sender)
    if thread.note:
        notes.append(thread.note)
    elif thread.idle_note:
        notes.append(thread.idle_note)

    # A `[reply-optional]` referent takes every row a `[reply-once]` one takes.
    once_like = ml is not None and ml.posture in (machine_line.POSTURE_ONCE,
                                                  machine_line.POSTURE_OPTIONAL)
    once_by_other = once_like and verified and author.qualified != sender.qualified
    if ml is not None and verified and ml.posture == machine_line.POSTURE_NONE:
        kind = REF_NO_REPLY
    elif thread.open and not thread.closed:
        kind = REF_IN_THREAD
    elif thread.open and once_by_other:
        kind = REF_ONCE_CLOSED
    elif thread.open:
        kind = REF_CLOSED
    elif once_like:
        kind = REF_ONCE
    else:
        kind = REF_OTHER
    posture = _send_posture(typed, kind, exempt=exempt)
    if posture == REFUSE_ONCE_OPEN:
        what = (OPTIONAL_MESSAGE if ml.posture == machine_line.POSTURE_OPTIONAL
                else ONCE_ASK)
        _refuse(ctx, "once-not-open",
                (ONCE_NOT_OPEN_TOOL if tool else ONCE_NOT_OPEN).format(
                    what=what, names=names_text, new=new_flag()))
        return _REFUSED
    if posture == REFUSE_CLOSED:
        root = thread.root.id
        if thread.closed == "cap":
            text = (CLOSED_BY_CAP_TOOL if tool else CLOSED_BY_CAP).format(
                root=root, cap=thread.closed_cap, names=names_text, new=new_flag())
        elif thread.closed == "idle":
            text = (CLOSED_BY_IDLE_TOOL if tool else CLOSED_BY_IDLE).format(
                root=root, names=names_text, new=new_flag())
        else:
            closer, closed_by = thread.closer
            text = (CLOSED_BY_NONE_TOOL if tool else CLOSED_BY_NONE).format(
                root=root, closer=closer, id=closed_by, names=names_text, new=new_flag())
        _refuse(ctx, "thread-closed", text)
        return _REFUSED

    marks, lines = {}, []
    k = thread.count + 1
    if cap is not None or no_cap:
        if thread.note:
            # The check did not run: the flag is written as passed, and binds only if
            # its sender opened the thread.
            marks.update(cap=cap, no_cap=no_cap)
        elif not thread.open:
            _refuse(ctx, "cap-no-thread", CAP_NO_THREAD)
            return _USAGE
        elif thread.closed:
            _refuse(ctx, "cap-closed", CAP_CLOSED)
            return _REFUSED
        elif sender.qualified != thread.opener:
            _refuse(ctx, "cap-not-opener", CAP_NOT_OPENER.format(opener=thread.opener))
            return _REFUSED
        elif cap is not None and cap < k:
            _refuse(ctx, "cap-below", CAP_BELOW.format(k=k))
            return _REFUSED
        else:
            marks.update(cap=cap, no_cap=no_cap)
            lines.append(_open_line(cap, no_cap=no_cap, ctx=ctx))
    if thread.open and not thread.closed and not thread.note:
        in_force = None if no_cap else (cap if cap is not None else thread.cap)
        if in_force is not None:
            if k >= in_force:
                marks["thread_mark"] = machine_line.THREAD_LAST
                lines.append(LAST_SENT)
            elif k == in_force - 1 and posture != machine_line.POSTURE_NONE:
                marks["thread_mark"] = machine_line.THREAD_ONE_LEFT
                lines.append(ONE_LEFT_SENT)
    return posture, marks, lines, notes


def _read_thread(ctx: Context, referent, sender) -> ThreadRead:
    """The open-thread check's read for a reply to `referent`.

    Walk `re:` up to the root; a root that is a verified `#names` message
    carrying `[open]` makes an open thread, and any other root makes none, with no NOTE.
    Then the members, in one read after the root; the verified ones count. The cap in
    force is the newest cap token on a verified message by the opener, else the
    configured default. Closed by the cap, then by idle, then by a none reply, the first
    that holds. A read that fails, or may have been cut short, leaves the check not run
    and says why.
    """
    from .daemon import _epoch
    thread = ThreadRead()
    try:
        with ctx.db() as db:
            room = directory.room_by_name(db, NAMES)
            names_channel = room["room_id"] if room else None
            cur = referent
            hops = 0
            while True:
                cml = machine_line.parse(cur.content)
                if cml is None or cml.reply_to is None:
                    break
                hops += 1
                if hops > constants.THREAD_WALK_LIMIT:
                    thread.note = THREAD_NOTE_LONG
                    return thread
                parent = ctx.record.get_message(cml.reply_to)
                if parent is None:
                    thread.note = THREAD_NOTE_MISSING.format(id=cml.reply_to)
                    return thread
                cur = parent
            root = cur
            rml = machine_line.parse(root.content)
            if (rml is None or not rml.open_mark or names_channel is None
                    or root.channel_id != names_channel):
                return thread
            root_author = attribution.from_record(db, root)
            if root_author.attribution != attribution.VERIFIED:
                return thread
            after = ctx.record.history(names_channel, after=root.id)
            bound = getattr(ctx.record, "history_bound", constants.RESCAN_LIMIT)
            if bound is not None and len(after) >= bound:
                thread.note = THREAD_NOTE_LONG
                return thread
            members, ids = [], {root.id}
            for m in sorted(after, key=lambda x: int(x.id)):
                mml = machine_line.parse(m.content)
                if mml is None or mml.reply_to not in ids:
                    continue
                ids.add(m.id)
                who = attribution.from_record(db, m)
                if who.attribution == attribution.VERIFIED:
                    members.append((m, mml, who))
        thread.open, thread.root = True, root
        thread.opener = root_author.qualified
        thread.count = len(members)
        cap = None
        token_seen = False
        for m, mml, who in reversed([(root, rml, root_author)] + members):
            if who.qualified == thread.opener and (mml.cap is not None or mml.no_cap):
                cap, token_seen = (None if mml.no_cap else mml.cap), True
                break
        if not token_seen:
            cap = _configured_cap(ctx)
        thread.cap = cap
        # 1. the cap
        for n, (m, mml, who) in enumerate(members, 1):
            if mml.thread_mark == machine_line.THREAD_LAST:
                thread.closed, thread.closed_cap = "cap", n
                return thread
        if cap is not None and thread.count >= cap:
            thread.closed, thread.closed_cap = "cap", cap
            return thread
        # 2. idle
        items = [(root, root_author)] + [(m, who) for m, _mml, who in members]
        idle, why = _thread_idle(ctx, items, sender, _epoch)
        if why is not None:
            thread.idle_note = IDLE_NOTE.format(error=why)
        elif idle:
            thread.closed = "idle"
            return thread
        # 3. closed by none
        for m, mml, who in members:
            if mml.posture == machine_line.POSTURE_NONE:
                thread.closed, thread.closer = "none", (who.qualified, m.id)
                return thread
    except Exception as exc:  # noqa: BLE001 -- every failure here only relaxes
        return ThreadRead(note=THREAD_NOTE_ERROR.format(error=exc))
    return thread


def _thread_idle(ctx: Context, items, sender, epoch) -> tuple[bool, str | None]:
    """(is the thread idle for this replier, or why the idle clause did not run).

    Each message's readable time: its post time if the replier wrote it; else when the
    daemon handed it to the replier; else none yet, if the daemon still holds it or has
    it pending for the replier (then the thread is not idle); else its post time, if it
    was posted since the daemon started; else when the daemon started."""
    theirs = [m for m, who in items if who.qualified != sender.qualified]
    answer = {"since": 0.0, "handed": {}, "waiting": []}
    if theirs:
        try:
            client = ctx.daemon()
            try:
                answer = client.call("readable", {"identity": sender.qualified,
                                                  "ids": [m.id for m in theirs]})
            finally:
                client.close()
        except Exception as exc:  # noqa: BLE001 -- a failed read lets the reply through
            return False, str(exc)
    since = float(answer.get("since") or 0.0)
    handed = answer.get("handed") or {}
    waiting = set(answer.get("waiting") or ())
    times = []
    for m, who in items:
        posted_at = epoch(m.timestamp)
        if who.qualified == sender.qualified:
            times.append(posted_at)
        elif m.id in handed:
            times.append(float(handed[m.id]))
        elif m.id in waiting:
            return False, None
        elif posted_at >= since:
            times.append(posted_at)
        else:
            times.append(since)
    return ctx.clock() - max(times) >= constants.THREAD_IDLE, None


def _new_flag(ctx: Context, sender, resolved) -> str:
    """` --new` when a plain send from this sender to `resolved` would meet the
    single-reply refusal, so a cure that names a new send is one the rules accept; empty
    otherwise, whenever that check's reads fail, and on a context that notes open asks,
    where no plain send meets that refusal."""
    if _noting(ctx):
        return ""
    try:
        client = ctx.daemon()
        try:
            nominated, note = _nominated_asks(client, sender, resolved)
        finally:
            client.close()
        if note or not nominated:
            return ""
        open_asks, _notes = _open_asks(ctx, sender, nominated, resolved)
    except Exception:  # noqa: BLE001 -- a failed read lets the plain send through
        return ""
    return " --new" if open_asks else ""


# ------------------------------------------------------------------ the single-reply check

#: The NOTE a send carries when the single-reply check did not run. Each one
#: lets the send through.
ASK_CHECK_NO_ANSWER = "NOTE: the single-reply check did not run (the daemon did not answer)."


def _nominated_asks(client, sender, resolved) -> tuple[list[str], str | None]:
    """(the ask ids the daemon nominates, or a NOTE saying the check did not run).

    `DaemonOffline` cannot reach here in the ordinary way -- the verb exits 75 before
    resolution when the daemon is down -- but a daemon that closes the connection in
    between is a daemon that did not answer, and it lets the send through like one.
    """
    try:
        answer = client.call("asks", {"sender": sender.qualified,
                                     "recipients": list(resolved)})
    except (DaemonTimeout, DaemonOffline):
        return [], ASK_CHECK_NO_ANSWER
    except DaemonError as exc:
        return [], f"NOTE: the single-reply check did not run (the daemon said: {exc})."
    return [str(i) for i in answer.get("asks") or ()], None


def _open_asks(ctx: Context, sender, nominated, resolved) -> tuple[list, list[str]]:
    """([(ask, asker)] for each nominated ask `open_for` holds on, and NOTEs).

    Each ask is read with `get_message`, and the replies after it with `history`, through
    the record the verb already holds. ANY error there -- `RecordError`,
    `DaemonOffline`, the local backend's own `sqlite3.Error`, or anything else the check
    cannot finish -- treats that ask as not open and says so; if the record is truly
    broken the post itself fails, with exit 1.
    """
    now = ctx.clock()
    found, notes = [], []
    try:
        db_context = ctx.db()
        with db_context as db:
            room = directory.room_by_name(db, NAMES)
            names_channel = room["room_id"] if room else None
            for ask_id in nominated:
                try:
                    ask = ctx.record.get_message(ask_id)
                    asker = open_for(db, ask, sender, now=now, names_channel=names_channel,
                                     record=ctx.record,
                                     replies=lambda a=ask_id: ctx.record.history(
                                         names_channel, after=a))
                except Exception as exc:  # noqa: BLE001 -- every failure here only relaxes
                    notes.append(f"NOTE: the single-reply check could not read msg {ask_id} "
                                 f"from the record ({exc}), so it did not hold this send.")
                    continue
                # The daemon nominated it for this send's recipients; the verb keeps that
                # fact its own too, so a stale nomination can only let the send through.
                if asker is not None and asker.qualified in resolved:
                    found.append((ask, asker))
    except Exception as exc:  # noqa: BLE001 -- every failure here only relaxes
        found = []
        for ask_id in nominated:
            notes.append(f"NOTE: the single-reply check could not read msg {ask_id} "
                         f"from the record ({exc}), so it did not hold this send.")
    return found, notes


def open_for(db, ask, sender, *, now: float, names_channel, replies, record=None):
    """The asker, when `ask` binds `sender` to a single reply that is still owed; else
    None. Every clause must hold:

      1. `ask` is a `#names` message whose line zero parses with posture `once`;
      2. `from_record` says `verified`, and the asker is not the sender;
      3. some tag on its line zero names the sender (`_tag_matches`, by the one rule,
         with no daemon call);
      4. its timestamp is within `ASK_TTL` of `now`;
      5. no message after it, attributed by `from_record` to the sender, carries
         `re:<ask id>` and addresses the asker.

    `replies` is called only once clauses 1 to 4 hold: it reads the record after the
    ask. Whatever it raises is the caller's to handle, as a read that failed.
    """
    from .daemon import _epoch
    if ask is None or names_channel is None or ask.channel_id != names_channel:
        return None
    ml = machine_line.parse(ask.content)
    if ml is None or ml.posture != machine_line.POSTURE_ONCE:
        return None                                              # 1
    asker = attribution.from_record(db, ask)
    if asker.attribution != attribution.VERIFIED or asker.qualified == sender.qualified:
        return None                                              # 2
    if not any(_tag_matches(t, sender.qualified) for t in ml.recipients):
        return None                                              # 3
    if now - _epoch(ask.timestamp) > constants.ASK_TTL:
        return None                                              # 4
    for m in replies():                                          # 5
        if m.channel_id != names_channel or int(m.id) <= int(ask.id):
            continue
        rml = machine_line.parse(m.content)
        if rml is None or rml.reply_to != ask.id:
            continue
        if attribution.from_record(db, m).qualified != sender.qualified:
            continue
        if any(_tag_matches(t, asker.qualified) for t in rml.recipients):
            return None
    return asker


def _cure_flags(args, *, tool: bool = False) -> str:
    """The flags the sender typed that the reply also takes, as they go on the cure line:
    `--held` (every recipient takes it), `--standing`, and `--posture` when it was none,
    optional or once. A reply to a once ask refuses `--posture open`, so it is not
    carried.
    `--audience` is left out: a reply takes the ask's.

    `--steer` names the typed wish to steer, whichever spelling was typed.

    `tool`: the same, as the tools' parameters (`, steer: true`). A tool passes no
    `--held` or `--standing`, so only `steer`, `expires` and `posture` can be named."""
    if args is None:
        return ""
    if tool:
        params = ["steer: true"] if getattr(args, "interrupt", False) else []
        if getattr(args, "expires", None) is not None:
            params.append(
                f"expires: {args.expires}")  # noqa: MX7 -- a typed --expires echoed
        typed = getattr(args, "posture", None)
        if typed in (machine_line.POSTURE_NONE, machine_line.POSTURE_OPTIONAL,
                     machine_line.POSTURE_ONCE):
            params.append(f"posture: {typed}")
        return "".join(f", {param}" for param in params)
    flags = ["--held"] if getattr(args, "held", False) else []
    if getattr(args, "interrupt", False):
        flags.append("--steer")
    if getattr(args, "expires", None) is not None:
        flags.append(f"--expires {args.expires}")  # noqa: MX7 -- a typed --expires echoed
    if getattr(args, "standing", False):
        flags.append("--standing")
    typed = getattr(args, "posture", None)
    if typed in (machine_line.POSTURE_NONE, machine_line.POSTURE_OPTIONAL,
                 machine_line.POSTURE_ONCE):
        flags.append(f"--posture {typed}")
    return "".join(f" {flag}" for flag in flags)


def _ask_refusal(open_asks, tags, resolved, *, now: float, args=None,
                 cures: str = CURES_CLI) -> str:
    """What a refused plain send prints: who asked, when, and both cures, in the
    vocabulary `cures` names: command lines, or the tools and their parameters. The
    connector's words name only the reply cure, as `send` with `reply_to`: it has no
    `new`."""
    from .daemon import _epoch
    open_asks = sorted(open_asks, key=lambda pair: int(pair[0].id), reverse=True)
    newest = open_asks[0][0].id
    if cures == CURES_CONNECTOR:
        cure = (f"send with reply_to: {newest}" if len(resolved) == 1 else
                f"send to {_and(tags)} with reply_to: {newest}"
                ) + _cure_flags(args, tool=True)
        tail = "Nothing was sent."
    elif cures == CURES_TOOL:
        cure = (f"the reply tool with message_id: {newest}" if len(resolved) == 1 else
                f"the send tool to {_and(tags)} with reply_to: {newest}"
                ) + _cure_flags(args, tool=True)
        tail = ("If it is something else, set new: true and it goes as a new message. "
                "Nothing was sent.")
    else:
        cure = (f'moxi comms reply {newest} "text"' if len(resolved) == 1 else
                f'moxi comms send {",".join(tags)} --reply-to {newest} "text"'
                ) + _cure_flags(args)
        tail = ("If it is something else, add --new and it goes as a new message. Nothing "
                "was sent.")
    if len(open_asks) == 1:
        ask, asker = open_asks[0]
        return "\n".join([
            f"{asker.qualified} asked you for a single reply in msg {ask.id} "
            f"({_ago(now - _epoch(ask.timestamp))}), and it is still open. If this "
            "message is that reply, send it with",
            f"  {cure}",
            f"so it threads and closes the ask. {tail}"])
    lines = [f"{len(open_asks)} single-reply asks to you are still open from the "
             "recipients of this message:"]
    lines += [f"  msg {ask.id} from {asker.qualified} "
              f"({_ago(now - _epoch(ask.timestamp))})" for ask, asker in open_asks[:3]]
    if len(open_asks) > 3:
        lines.append(f"  (and {len(open_asks) - 3} more)")
    lines += ["If this message is the reply to one of them, send it threaded to that one, "
              "as in",
              f"  {cure}",
              f"so it closes that ask. {tail}"]
    return "\n".join(lines)


#: How many open asks the open-asks NOTE lists, and how much of each one's first line.
OPEN_ASKS_LISTED = 3
ASK_LINE_MAX_CHARS = 100


def _open_asks_note(open_asks, resolved, *, now: float) -> str:
    """The NOTE a send carries, on a context that notes open asks, for the single-reply
    asks to its sender still open from its recipients: newest first, at most
    `OPEN_ASKS_LISTED` of them with a count of the rest, each with its age and its
    text's first line, then how to answer one, in the connector's words."""
    from .daemon import _epoch
    open_asks = sorted(open_asks, key=lambda pair: int(pair[0].id), reverse=True)
    count = len(open_asks)
    whom = "this recipient" if len(set(resolved)) == 1 else "these recipients"
    lines = [f"Still open: {count} single-reply ask{'' if count == 1 else 's'} to you "
             f"from {whom}."]
    for ask, asker in open_asks[:OPEN_ASKS_LISTED]:
        line = (f"  msg {ask.id} from {asker.qualified} "
                f"({spoken_ago(now - _epoch(ask.timestamp))})")
        first = _ask_first_line(ask.content)
        lines.append(f"{line}: {first}" if first else line)
    if count > OPEN_ASKS_LISTED:
        lines.append(f"  and {count - OPEN_ASKS_LISTED} more")
    lines.append(("Answer it" if count == 1 else "Answer one")
                 + " with send and reply_to set to its id.")
    return "\n".join(lines)


def _ask_first_line(content) -> str:
    """An ask's first line of text below line zero, scrubbed of control and format
    characters like any returned body, and cut to `ASK_LINE_MAX_CHARS` with `...` when
    it is longer. Every break `envelope.lines` knows ends a line, so the line holds none."""
    _line_zero, _, body = str(content).partition("\n")
    for raw in envelope.lines(body):
        line = scrub(raw).strip()
        if line:
            if len(line) > ASK_LINE_MAX_CHARS:
                return line[:ASK_LINE_MAX_CHARS].rstrip() + "..."
            return line
    return ""


def spoken_ago(seconds) -> str:
    """How long ago, as it is read aloud: `just now`, `5 minutes ago`, `14 hours ago`,
    `2 days ago`, or `at an unknown time` for None."""
    if seconds is None:
        return "at an unknown time"
    seconds = max(0.0, float(seconds))
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size:
            n = int(seconds // size)
            return f"{n} {unit}{'' if n == 1 else 's'} ago"
    return "just now"


def _names_of(held) -> str:
    """`a's`, `a's and b's`, `a's, b's and c's`."""
    return _and([f"{state.target}'s" for state in held])


def _and(words) -> str:
    """`a`, `a and b`, `a, b and c`."""
    words = list(words)
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def _refusal_reason(state) -> str:
    """Why one recipient refuses the post, as it goes on the refusal's first line: comms
    could not read its cache, it unbound mid-check, or the `session` query failed."""
    q = state.target
    if state.reason == cache.NOT_BOUND:
        return f"{q} unbound while comms was checking it"
    if state.kind == cache.NO_CACHE and state.code == cache.MODULE_ABSENT:
        return (f"comms could not read {q}'s cache: the cache module is not installed "
                f"or does not load, and comms' config sets [cache] required = true "
                f"(install it: {cache.INSTALL})")
    if state.adapter is None:
        return (f"comms could not ask the daemon about {q} "
                f"({state.reason or 'no reason given'})")
    return f"comms could not read {q}'s cache ({state.reason or 'no reason given'})"


def _hold_text(refused, *, others: bool = False) -> str:
    """The refusal for reads comms cannot make: exit 75, nothing posted.
    It opens with "Nothing was sent:" and each refused recipient's reason, says how to
    reach the others when the post had others, tells the sender to send it again, and
    closes with "Nothing was sent." -- so the first line and the last both say it."""
    refused = list(refused)
    lines = ["Nothing was sent: " + "; ".join(map(_refusal_reason, refused)) + "."]
    if others:
        lines.append("To reach the other recipients now, send it again without "
                     f"{_and(state.target for state in refused)}.")
    lines.append("Send it again in a moment; a read that succeeds holds or delivers it.")
    lines.append("Nothing was sent.")
    return "\n".join(lines)


def _session_only_sentence(names) -> str:
    """What drops an `agent-N`'s held mail: every way its
    binding ends."""
    if len(names) == 1:
        return (f"{names[0]} is a session-only name: if the session ends, its comms "
                "connection drops or the comms daemon restarts first, the message is "
                "dropped.")
    return (f"{_and(names)} are session-only names: if one's session ends, its comms "
            "connection drops or the comms daemon restarts first, the message is dropped "
            "for it.")


def _held_last_line(held, *, tiers: dict, operator: bool = False) -> str:
    """A held send's last line: for each held recipient, only the releases that exist
    for its tier. A chosen or standing name reads it after its own next turn, or when
    its session is cleared, compacted or restarted; an `agent-N` only in its current
    session, and its mail is dropped when its binding ends. One clause per kind
    present."""
    names = [state.target for state in held]
    session_only = [q for q in names if tiers.get(q) == TIER_EPHEMERAL]
    lasting = [q for q in names if q not in session_only]
    clauses = []
    if lasting:
        clauses.append(
            f"{lasting[0]} reads this after its own next turn, or when its session is "
            "cleared, compacted or restarted."
            if len(lasting) == 1 else
            f"{_and(lasting)} read this after their own next turns, or when their "
            "sessions are cleared, compacted or restarted.")
    if session_only:
        clauses.append(
            f"{session_only[0]} reads this after its own next turn in this session (when "
            "the operator types into it, or its first turn after a /clear)."
            if len(session_only) == 1 else
            f"{_and(session_only)} read this after their own next turns in their current "
            "sessions (when the operator types into them, or their first turns after a "
            "/clear).")
        clauses.append(_session_only_sentence(session_only))
    one = len(names) == 1
    line = "Sent and held: " + " ".join(clauses) + (
        f" Nothing wakes {'it' if one else 'them'} for this message alone.")
    if operator:
        line += (f" To reach {'it' if one else 'them'} now, type into "
                 f"{'its session' if one else 'their sessions'} yourself.")
    return line


def _reply_audience(referent, passed: str | None) -> tuple[str | None, str | None]:
    """(the audience the reply carries, or a refusal).

    "The original carries" means the original's LINE ZERO. An audience the daemon filled
    in at delivery is not on line zero, so it is not copied here; the daemon's own index
    carries that chain. A referent that is not in the record, or whose line zero is
    prose, carries nothing, and the reply posts as typed.
    """
    ml = machine_line.parse(referent.content) if referent is not None else None
    original = ml.audience if ml is not None else None
    if original is None or passed is None or passed == original:
        return (original or passed), None
    return None, (
        f"message {referent.id} is for audience {original!r}, and a reply cannot change "
        f"its audience to {passed!r}: the audience belongs to the exchange, which the ask "
        f"set. Nothing was sent. Drop --audience (the reply carries {original!r} on its "
        "own), or, if this is for someone else, send it as a new message rather than a "
        "reply.")


def _bodies(args, ctx: Context, resolved, reply_to, audience=None, *,
            next_turn: bool = False, cold_at=None, posture: str | None = None,
            open_mark: bool = False, cap: int | None = None, no_cap: bool = False,
            thread_mark: str | None = None, interrupt: bool = False,
            expires_at: int | None = None, tail: str = "") -> list[str] | None:
    """The postable body for one `send`, as a one-item list, or None when it is over
    the cap, its text or `tail` ends in a words line, or its words can't go on one,
    and refused; the refusal is printed here.

    The record seam declares `max_content_length`, the one cap on one message
    (`record.MAX_CONTENT_LENGTH`). Comms does not split: over the cap, nothing is sent.

    Only `args.text`, `args.words` and `args.asked` are read off `args`; `tail` is added
    after the text (the questions a send names), and the words line (`words.compose`)
    after that, so it stays last. `args.words` is the operator's quotes and
    `args.asked` the question they answered, from a message tool's structured inputs
    or the page's send box, or from a command's `--message-file` (`message_file.read`);
    either one unset or missing is None, and a command's send without the file carries
    neither. The cap counts the whole body, words line included.
    `[held]` (`next_turn`), the cold-at, `posture`,
    `[open]`, the cap tokens, the thread mark, `[interrupt]` and the expiry are keywords the verb decided on its
    checks; None is the open posture with no explicit token, exactly as `format_line`
    has it.
    """
    line = machine_line.format_line(resolved, reply_to=reply_to, audience=audience,
                                    next_turn=next_turn, cold_at=cold_at, posture=posture,
                                    open_mark=open_mark, cap=cap, no_cap=no_cap,
                                    thread_mark=thread_mark, interrupt=interrupt,
                                    expires_at=expires_at)
    if words.parse(args.text) or words.parse(f"{args.text}{tail}"):
        _refuse(ctx, "words-line",
                f"that message ends in a {words.SIGIL} line, the line that carries the "
                "operator's exact words, and comms doesn't take one typed into a "
                "message's text. Nothing was sent. Leave the line out, or put a line of "
                "your own after it if you are only showing it.")
        return None
    content = f"{args.text}{tail}"
    said, asked = getattr(args, "words", None), getattr(args, "asked", None)
    if said is not None or asked is not None:
        try:
            carried = words.compose(words.validate(said or [], asked))
        except words.WordsRefused as exc:
            _refuse(ctx, "words-shape",
                    f"the operator's words can't go on that message: {exc}. Nothing was "
                    f"sent. Give words 1 to {words.SAID_MAX} quotes, each one thing the "
                    "operator said, exactly as heard, on one line and not empty, at most "
                    f"{words.WORDS_MAX_CHARS} characters with asked; give asked only "
                    "beside words, or leave both out.")
            return None
        content = f"{content}\n{carried}" if content else carried
    body = f"{line}\n{content}"
    limit = ctx.record.max_content_length
    if len(body) <= limit:
        return [body]
    _refuse(ctx, "too-long",
            f"that message is {len(body)} characters with its routing line, over the "
            f"{limit}-character cap on one message. Nothing was sent. Put the content "
            "somewhere it can live (a file, a note, a paste) and send a pointer to it "
            "instead.")
    return None


def _ago(seconds) -> str:
    """How long ago, in the units a person reads at a terminal."""
    if seconds is None:
        return "never"
    seconds = max(0.0, float(seconds))
    if seconds < 90:
        return f"{seconds:.0f}s ago"
    if seconds < 5400:
        return f"{seconds / 60:.0f}m ago"
    return f"{seconds / 3600:.1f}h ago"


#: Moved to `scoping.tag_matches`; the old name stays for the callers here.
_tag_matches = tag_matches


def _refused_tag(tag: str, error) -> str:
    """A resolution refusal as the verb prints it: the daemon's sentence, under the tag
    it was for. A sentence that already opens with the tag (a retired identity's) is
    printed as it came, so the tag is not said twice."""
    text = str(error)
    return text if text.startswith(f"{tag} ") else f"{tag}: {text}"



# --------------------------------------------------------------------------- the run

def run_reserved(ctx: Context, args, *, module: str | None, name: str,
                 tags) -> SendResult:
    """`run` for a module's send under its reserved name `name` (`api.send_as`), or,
    with `module` None, a program's send under a name it registered (`moxi comms send
    --as`, `api.send_under`)."""
    capture, outer = _Capture(), ctx.capture
    ctx.capture = capture
    try:
        try:
            code = _send_reserved(args, ctx, module=module, name=name, tags=list(tags))
        except config.ConfigError as exc:
            ctx.refuse("config", str(exc))
            code = _REFUSED
    finally:
        ctx.capture = outer
    result = _result(code, capture, ctx, check=bool(getattr(args, "check", False)))
    from . import reserved
    reserved.trace_send(module, name, sent=result.outcome == OUTCOME_SENT,
                        credential=(result.refusal is not None
                                    and result.refusal.code == "credential"),
                        holder=(reserved.MODULE_HOLDER if module else
                                reserved.PROGRAM_HOLDER))
    return result


def run_scoped(ctx: Context, args, *, module: str, parent: str, word=None,
               tags) -> SendResult:
    """`run` for a send under `module`'s scoped sender for `parent` (`word`, or the one
    word the module declares), to `tags`, which must name the parent alone. A send
    refused for its credential leaves the doctor a record, as `run_reserved` does."""
    capture, outer = _Capture(), ctx.capture
    ctx.capture = capture
    seen: dict = {}
    try:
        try:
            code = _send_scoped(args, ctx, module=module, parent=parent, word=word,
                                tags=list(tags), seen=seen)
        except config.ConfigError as exc:
            ctx.refuse("config", str(exc))
            code = _REFUSED
    finally:
        ctx.capture = outer
    result = _result(code, capture, ctx, check=bool(getattr(args, "check", False)))
    if seen.get("word"):
        from . import scoped
        scoped.trace_send(module, seen["word"], sent=result.outcome == OUTCOME_SENT,
                          credential=(result.refusal is not None
                                      and result.refusal.code == "credential"))
    return result


def run(ctx: Context, args, *, tags=None, sender=None) -> SendResult:
    """Run one send and hand back what it did. Nothing is printed: what the verb says is
    in the result's `lines()`.

    `args` carries the verb's fields by their flag names: `text`, `posture`, `cap`,
    `no_cap`, `audience`, `new`, `held`, `interrupt` (`--steer`, or its older spelling
    `--interrupt`), `expires`, `standing`,
    `new_name`, `check`, and either
    `reply_to` (with `tags`, the names) or `message_id` (the reply verb: the names come
    from the message it answers). `person`, read only on the operator's lane, is
    `PERSON_TEST` or a mark of True (`_person_mark`); without it the send has no mark. The sender is the one `ctx.env` describes, or
    `sender`, a `Sender.bound` (comms' tools, inside the daemon). `steer`, which only the
    connector's `send` passes, asks for `[interrupt]`, the stored mark of a message sent to
    steer, as `interrupt` does, apart from it: no note and no cure names it."""
    bound = _bound(sender)
    capture, outer = _Capture(), ctx.capture
    ctx.capture = capture
    try:
        try:
            if getattr(args, "message_id", None) is not None:
                code = _reply(args, ctx, bound=bound)
            else:
                code = _send(args, ctx, tags=list(tags or ()),
                             reply_to=getattr(args, "reply_to", None), channel_room=NAMES,
                             bound=bound)
        except config.ConfigError as exc:
            # A config file that does not load refuses the send, naming the key and the
            # fix.
            ctx.refuse("config", str(exc))
            code = _REFUSED
    finally:
        ctx.capture = outer
    return _result(code, capture, ctx, check=bool(getattr(args, "check", False)))


def _bound(sender) -> Sender | None:
    """`sender` as `run` and `delete` take it: None, or a `Sender.bound`. Every other
    kind is described by the context's environment, never handed in."""
    if sender is None:
        return None
    if not isinstance(sender, Sender) or sender.kind != "bound":
        raise TypeError("sender= takes only a bound sender; every other sender is read "
                        "from the context's environment")
    return sender


def _result(code: int, capture: _Capture, ctx, *, check: bool) -> SendResult:
    said, notes = tuple(capture.said), tuple(capture.notes)
    if code != _OK:
        outcome, exit_code = _ENDS.get(code, (OUTCOME_FAILED, moxi_exit.ERROR))
        refusal = capture.refusal or Refusal(outcome, "\n".join(map(str, said)))
        return SendResult(outcome=outcome, refusal=refusal, notes=notes, said=said,
                          code=exit_code)
    recipients = (_recipients(capture.plan, ctx) if capture.plan is not None else ())
    if check:
        return SendResult(outcome=OUTCOME_WOULD_SEND, recipients=recipients, notes=notes,
                          said=said)
    message_id = None if capture.message_id is None else str(capture.message_id)
    return SendResult(outcome=OUTCOME_SENT, message_id=message_id, recipients=recipients,
                      notes=notes, said=said, code=capture.code,
                      replies_until=capture.replies_until,
                      reply_notes=tuple(capture.reply_notes))


def unchecked_line(state) -> str:
    """An `unchecked` recipient's reason: comms delivered it with no clock to read its
    cache by, and says which."""
    return UNCHECKED_NOTE.format(name=state.target,
                                 why=state.reason or state.code or "no clock to count by")


#: The extension group whose entries add a line under a cold recipient's hold line. comms
#: calls each as `hold_line(by, recipient, session, *, env) -> str | None`: `by` the
#: sender's qualified name, `recipient` the cold name, `session` its session id.
HOLD_LINES = "moxi.comms.hold_lines"


def _cold_lines(ctx, sender, state) -> str:
    """The lines of a recipient that waits (`cache.waits`): `cache.hold_line`, then each
    answer of a `moxi.comms.hold_lines` entry, one line each, in the entries' name order. An entry
    that raises or answers anything but text or None is logged and adds nothing, so a
    send never fails on one."""
    lines = [cache.hold_line(state)]
    by = getattr(sender, "qualified", None) or OPERATOR
    for entry in modules.extensions(HOLD_LINES):
        name = getattr(entry, "name", "?")
        try:
            got = entry.load()(by, state.target, state.session_id, env=ctx.env)
        except Exception as exc:  # noqa: BLE001 - an entry's fault costs only its line
            log.warning("hold line entry %s raised %s: %s; its line is left out", name,
                        type(exc).__name__, exc)
            continue
        if got is None:
            continue
        if not isinstance(got, str):
            log.warning("hold line entry %s answered %s, not text; its line is left out",
                        name, type(got).__name__)
            continue
        if got.strip():
            lines.append(got.strip())
    return "\n".join(lines)


def _recipients(plan, ctx) -> tuple:
    """One `Recipient` per resolved name, in line zero's order, from the plan the checks
    made: the plan is what the post printed its lines from, so the data and the text say
    the same.

    `waiting` is a bound recipient whose session has no turns endpoint, as the daemon
    reports it for a binding whose adapter says so (a Claude session's), or the Claude
    apps' chat while no ring can wake it (`_asleep`); a held recipient
    reads held, since its mail waits for a release point either way. A recipient that
    waits on its cache read has its lines as its reason (`SendPlan.cold`), after the
    `--held` NOTE on a flagged send."""
    unbound = {q for q, _tier in plan.deferred}
    held = {state.target: state for state in plan.held}
    cold_at = {}
    for qualified, value in zip(plan.resolved, plan.cold_at or ()):
        cold_at.setdefault(qualified, value)
    out = []
    for qualified in dict.fromkeys(plan.resolved):
        if qualified == OPERATOR:
            delivery, reason = DELIVERY_OPERATOR, None
        elif qualified in unbound:
            delivery, reason = DELIVERY_UNBOUND, NOT_BOUND_NOTE.format(name=qualified)
        elif plan.flagged:
            delivery = DELIVERY_HELD_FLAG
            reason = (HELD_NOTE_SESSION_ONLY.format(name=qualified) + " "
                      + _session_only_sentence([qualified])
                      if plan.tiers.get(qualified) == TIER_EPHEMERAL
                      else HELD_NOTE.format(name=qualified))
            if qualified in plan.cold:
                reason += "\n" + plan.cold[qualified]
        elif qualified in held:
            delivery, reason = DELIVERY_HELD_COLD, plan.cold[qualified]
        elif qualified in plan.handed:
            delivery, reason = DELIVERY_WAITING, _handed_note(plan, qualified)
        elif qualified in plan.waiting:
            delivery, reason = DELIVERY_WAITING, _waiting_note(
                qualified, plan.waiting[qualified], ctx)
        elif qualified in plan.unchecked:
            delivery, reason = DELIVERY_UNCHECKED, unchecked_line(plan.unchecked[qualified])
        else:
            delivery, reason = DELIVERY_LIVE, None
        at = cold_at.get(qualified)
        at = None if at is None or at == machine_line.COLD_AT_LIVE else int(at)
        out.append(Recipient(qualified, delivery, at, reason,
                             steers=_steers(plan, qualified, delivery)))
    return tuple(out)


def _steers(plan, qualified: str, delivery: str) -> bool | None:
    """`Recipient.steers`: False where the send said this one can't be steered, True
    where the daemon said it can and the message is delivered now, else None."""
    if qualified in plan.steer_notes:
        return False
    if (plan.steers.get(qualified) is True
            and delivery in (DELIVERY_LIVE, DELIVERY_UNCHECKED)):
        return True
    return None


# --------------------------------------------------------------------------- delete

#: What a delete came to. `deleted`: withdrawn from at least one recipient. `unknown`:
#: the request was written and no answer came, so it may have been withdrawn.
DELETE_DELETED = "deleted"
DELETE_OUTCOMES = ("deleted", OUTCOME_REFUSED, OUTCOME_OFFLINE, OUTCOME_FAILED,
                   OUTCOME_UNKNOWN)
DELETE_EXIT_CODES = {DELETE_DELETED: moxi_exit.OK, OUTCOME_REFUSED: moxi_exit.REFUSED,
                     OUTCOME_OFFLINE: moxi_exit.TEMPFAIL, OUTCOME_FAILED: moxi_exit.ERROR,
                     OUTCOME_UNKNOWN: moxi_exit.ERROR}

#: What a delete says when its request was written and no answer came.
DELETE_NO_ANSWER = ("the daemon did not answer, so the message may have been withdrawn; "
                    "check `moxi comms explain` for a recipient before deleting it again")
DELETE_NO_ANSWER_TOOL = ("the daemon did not answer, so the message may have been "
                         "withdrawn; check the history tool before deleting it again")


@dataclass(frozen=True)
class DeleteResult:
    """What a delete did, as data. `withdrawn` names the recipients it was withdrawn
    from, `delivered` those that had it already, `expired` those whose copy expired
    first. `refusal` is set exactly when the outcome is not `deleted`. `lines()` is the
    verb's text, one line per recipient."""

    outcome: str
    message_id: str
    withdrawn: tuple = ()
    delivered: tuple = ()
    expired: tuple = ()
    refusal: Refusal | None = None
    said: tuple = ()

    @property
    def exit_code(self) -> int:
        return DELETE_EXIT_CODES[self.outcome]

    def lines(self) -> list[str]:
        return [line for said in self.said for line in str(said).split("\n")]

    def to_dict(self) -> dict:
        return {"outcome": self.outcome, "message_id": self.message_id,
                "withdrawn": list(self.withdrawn), "delivered": list(self.delivered),
                "expired": list(self.expired),
                "refusal": None if self.refusal is None else
                {"code": self.refusal.code, "text": self.refusal.text}}


def delete(ctx: Context, message_id, *, sender=None) -> DeleteResult:
    """Withdraw `message_id`, sent by the identity `ctx.env` describes, from every
    recipient that hasn't had it in a digest. The sender is found as a send finds it:
    this session's claim, or the operator's lane, or it is `sender`, a `Sender.bound`.
    Nothing is printed: what the verb says is in the result's `lines()`."""
    bound = _bound(sender)
    mid = str(message_id).strip()
    capture, outer = _Capture(), ctx.capture
    ctx.capture = capture
    answer: dict | None = None
    try:
        if not mid.isdigit():
            _refuse(ctx, "message-id-shape",
                    f"{message_id!r} is not a message id (message ids are digits). "
                    "Nothing was withdrawn.")
            code = _USAGE
        else:
            code, answer = _delete(ctx, mid, bound=bound)
    finally:
        ctx.capture = outer
    said = list(capture.said)
    data = answer or {}
    withdrawn = tuple(data.get("withdrawn") or ())
    delivered = tuple(data.get("delivered") or ())
    expired = tuple(data.get("expired") or ())
    handed = tuple(data.get("handed") or ())
    lines = ([f"withdrawn from {q}" for q in withdrawn]
             + [f"already delivered to {q}" for q in delivered]
             + [f"expired before delivery to {q}" for q in expired]
             + [f"sent into {q}'s terminal and not shown there yet: dropped if it comes "
                "back from there" for q in handed])
    if code == _OK:
        if capture.stamp_ignored:
            lines.append(claimhold.STAMP_IGNORED.format(verb="Withdrawn",
                                                        name=capture.stamp_ignored))
        return DeleteResult(outcome=DELETE_DELETED, message_id=mid, withdrawn=withdrawn,
                            delivered=delivered, expired=expired,
                            said=tuple(lines + said))
    outcome = {_USAGE: OUTCOME_REFUSED, _REFUSED: OUTCOME_REFUSED,
               _OFFLINE: OUTCOME_OFFLINE, _AGAIN: OUTCOME_OFFLINE,
               _UNKNOWN: OUTCOME_UNKNOWN}.get(code, OUTCOME_FAILED)
    refusal = capture.refusal or Refusal(outcome, "\n".join(map(str, said)))
    return DeleteResult(outcome=outcome, message_id=mid, withdrawn=withdrawn,
                        delivered=delivered, expired=expired, refusal=refusal,
                        said=tuple(lines + said))


#: The refusals of a session's own claim, which a delete says in a send's words.
_CLAIM_REFUSALS = frozenset({"adapter-mismatch", "adapter-gone", "claim-refused"})


def _delete(ctx: Context, mid: str, *, bound=None):
    """The delete's sender and its one request: (step code, the daemon's answer, or the
    names a refusal carries)."""
    user, stamp_ignored = None, False
    if bound is not None:
        who, token = bound.identity, bound.token
    else:
        # Who this process deletes as: the one check a send and `whoami` make.
        verdict = claimhold.sender_verdict(ctx.env, timeout=ctx.deadline)
        refused = verdict.refused
        if refused is not None and refused.code == "outside-runtime":
            _refuse(ctx, refused.code, refused.text.removesuffix(" Nothing was sent.")
                    + " Nothing was withdrawn.")
            return _REFUSED, None
        if refused is not None and refused.code in _CLAIM_REFUSALS:
            return _refused_by(ctx, refused), None
        if verdict.lane == claimhold.LANE_AGENT:
            sender = _claim_identity(verdict.answer)
            token = _claim_token(ctx, sender, verdict.answer)
            if isinstance(token, int):
                return token, None
            who, stamp_ignored = sender.qualified, verdict.stamp_ignored
        elif verdict.lane == claimhold.LANE_OPERATOR:
            token, refused = operator_token(ctx, NAMES)
            if refused is not None:
                return _refused_by(ctx, refused), None
            who, user = OPERATOR, verdict.user_id
        else:
            _refuse(ctx, "no-identity",
                    "comms has no identity for this process to delete as: a session "
                    "deletes its own messages through its own claim socket, and the "
                    "operator from a terminal outside any session. Nothing was withdrawn.")
            return _REFUSED, None
    if stamp_ignored:
        _keep(ctx, stamp_ignored=who)
    client = None
    try:
        client = ctx.daemon()
        return _OK, client.delete(who, token, mid, user=user)
    except DaemonNoAnswer:
        _refuse(ctx, "delete-no-answer",
                DELETE_NO_ANSWER_TOOL if _tool(ctx) else DELETE_NO_ANSWER)
        return _UNKNOWN, None
    except VersionMismatch as exc:
        _refuse(ctx, "protocol-mismatch", str(exc))
        return _FAILED, None
    except DaemonOffline as exc:
        _refuse(ctx, "offline", f"{exc} Nothing was withdrawn.")
        return _OFFLINE, None
    except DaemonError as exc:
        names = {k: exc.data.get(k) for k in ("delivered", "expired")}
        names["handed"] = exc.data.get("handed")
        if exc.refused:
            _refuse(ctx, wire.CODE_NAMES.get(exc.code, "refused"),
                    f"{exc} — nothing was withdrawn.")
            return _REFUSED, names
        if exc.try_again:
            _refuse(ctx, "delete-again", f"{exc} Nothing was withdrawn; try again.")
            return _AGAIN, None
        _refuse(ctx, "delete-failed", f"{exc} Nothing was withdrawn.")
        return _FAILED, None
    finally:
        if client is not None:
            client.close()
