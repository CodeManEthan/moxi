"""comms' Claude Code adapter: the process that holds one launched session's comms.

`moxi comms claude` forks it before it execs `claude` (`session.launch`), one per session
it launches, and it lives as long as the session's `claude` process. It holds what the
claude-shim held when Claude Code spawned it as an MCP server: the session's daemon
binding, the claim socket, the `turned` and root evidence, and the queue, digests and owed
ledger (`ClaudeShim`, which this process runs). What it no longer holds is any way into
the session: turns is the one interface to a harness session, so this adapter is a turns
caller. It finds the session's endpoint, becomes its stop handler, watches its turn
events and hands each digest to it, named by the digest's id as its `ref`.

    the binding        ClaudeShim.start(): registered before `claude` starts
    the tool token     its hash registered after every bind, the first before `claude`
    the claim socket   ClaudeShim's ClaimHolder, rooted at the `claude` process
    finding            by the launch's proofs (below), once a second until an endpoint answers
    the stop handler   Session.handle_stops(on_stop): the decision is ClaudeShim.on_stop
    release points     each turn's end, once, and an idle session (no turn open, mail
                       queued)
    a digest           Session.deliver(text, ref=<digest>, by="comms", senders=<its
                       senders>), settled from its turn's end
    mail sent to steer Session.steer(text, ref=<digest>, by="comms", senders=<its
                       senders>) into the running turn

**Whose endpoint.** comms knows the session's harness only from turns' record of it, the
pid an endpoint answers, and takes an endpoint as this launch's only when the launch
proves it. The session's root is the wrapper's process; the launched process is what
the wrapper ran (on Linux and macOS the root itself, kept across the exec; on Windows
the wrapper's child, named on the adapter's stdin):

    the exec kept the pid   the endpoint's harness is the root (Linux, macOS)
    the session id          the endpoint answers the id the launch named, or the one a
                            look learned, as its own or an earlier one of its launch,
                            and its harness runs under the launched process (any system)

Either proof counts only for an endpoint whose harness is `claude`: an endpoint of
another name, one comms has no note for included, is closed and never taken. A launch
that names no id (an unnamed resume) has the first proof only. When nothing
answers by it but an endpoint runs under the root (a program that runs Claude as its
child), the adapter never takes that endpoint: it says once, in its log and the
session's note, that it can't tell which session is the launch's, and mail waits.

**Finding the endpoint.** Turns' Claude runner starts the endpoint at the session's
start, and it answers once it has its session id. Until this adapter has found it, mail
stays in the shim's queue and the daemon is told the session has no endpoint
(`ClaudeShim.notify_endpoint`), which a sender reads as `waiting`. A look takes the stop
handler, then the watch, whose facts are read at the subscription: no turn event falls
between what the look read and the first event the watch gives. The first look is a
release point when the session is idle (a `look` frame: no turn, nothing settled), so mail
the daemon held for a `ready` raised before the look is not left waiting. A later look,
after the endpoint went away, that reads the session idle sends `relook`: it releases the
rows of unflagged mail, and goes only after the look has settled the digests the loss
carried and the daemon has put their ids back as rows. A look also
learns the session id and reads `turned` from the turn number: a session that has had a
turn has `turned` set.

**Delivery.** Plain mail goes one digest at a time, at turn boundaries only: when a turn
ends (any turn: the person's, or the one that took the digest before it) or when the
session is idle with mail queued and the queue has stopped growing. turns' `deliver`
starts the turn now if the session is idle and else when the running turn ends. Every
hand-in, by `deliver` or `steer`, carries `by="comms"` and the names of the digest's
senders (`claude_shim.digest_senders`), which the session's `prompt` listeners read as
the prompt's `delivery_by` and `delivery_senders`.

**Mail sent to steer.** A queued message sent to steer, while a turn runs on a session
that offers `steer`, goes at once: the shim opens a digest of the mail sent to steer
alone, marks its frames `[steered]`, and the adapter steers it into the turn. A
steer refused `idle` (the turn ended between the check and the call) or `loading` falls
back to `deliver` with the same text, ref and senders, once; turns runs the text once
whichever way the race went. A session without `steer` takes mail sent to steer at the
boundary like any other. Where the launch says who may steer the session
(`ClaudeShim.steered_by`), any other sender's message is ordinary mail from then on and
waits for the boundary, unmarked.

**Settling.** The ack is the end of the turn that took the digest. turns' `turn.ended`
names every delivery the turn took, the opening one and each steered one, by ref, so each
digest settles from its own turn. A digest's own wait hears of that end too (its `Ended`),
on another connection, so the two race: whichever reports the turn first makes its one
release point, and every report of the same `turn_id` after it settles what is left of
the turn with a `turn_ended` marked `hand_in_failed`, which releases nothing. An end that
carries no `turn_id` is reported as it comes. The wait alone settles a digest whose
`turn.ended` never arrives. By the turn's outcome:

    turn ended answer                  handled: the daemon deletes its rows; a limit
                                       hold and its episode end
    turn ended otherwise               unhandled: the daemon hands it again later
    turn ended synthetic (no request)  unhandled, and a limit hold stands: no mail,
                                       plain or sent to steer, is handed in until a turn ends
                                       answer or the hold's deadline passes (the stated
                                       reset, else a backoff from 60 s to 30 min); the
                                       session's directors, else the queue owner, are
                                       told once per episode

What a hand-in's own outcome does before a turn names it:

    taken (an id, no value)            nothing yet: its turn's end settles it
    Refused idle/loading, a steer      one `deliver` with the same text and ref
    Refused gone                       unhandled at once; the endpoint is gone
    Refused (any other reason)         unhandled at once: the text never went in
    unknown (no id, no value)          waited on: the library resolves it by ref; a
                                       timeout keeps the digest open and waits again
    Lost, untied or expired            unhandled at once; the endpoint is kept
    Lost (any other)                   unhandled at once, unless its turn started; the
                                       endpoint is looked for again

**The endpoint's loss.** A watch that ends, a `Lost` that isn't untied or expired, or a
refusal `gone` means the endpoint went away (a plugin reload, a crash): the adapter
settles `unhandled` every open digest whose turn has not started, tells the daemon the
session has no endpoint, and looks again, which finds the same endpoint when it still
serves. A Stop in that gap is not held, and ends the turn.

A digest whose turn started (a `TurnStarted` or `TurnSteered` named its ref, and gave its
`turn_id`) is not settled by the loss, whichever way the loss arrives: it is carried. The
next look judges it before its watch starts. When the look reads that same turn open, the
digest stays open and that turn's end settles it, matched by its `turn_id` (the new
endpoint never saw the ref). Otherwise it settles `unhandled` there, and its rows go
again. A digest the adapter can't place is handed again: at least once, never lost.

**Esc.** turns reports an interrupted turn as `aborted`, so the turn's outcome says
whether the digest was handled.

**A headless launch** (`moxi comms claude --headless`) carries a brief and an exit rule
(`headless.ExitRule`), and its `claude` process is turns' Claude host
(`moxi-turns-claude-host`), which runs each turn as a `claude -p` run on the session. Its
claim records `headless` and `exit`, and its claim socket answers `end`. From the bind
the adapter keeps a `headless.ExitWatch` (`headless.HeadlessEnding`, as the Codex adapter
does). At the first look it hands the brief in, `deliver(<brief>, ref="brief")`, before
the look releases anything, and mail, steered mail included, waits for that turn's end.
Every turn feeds the watch, one Claude Code starts itself (a background subagent's or
monitor's report) included. While no turn runs, the watch asks for `done`'s read (a
`look`, then the daemon's `agents` answer once the turn's settle window has closed), for
`cold` the daemon's `session` read of its own name, and, before an automatic cause
fires, the session's busy count (`Session.agents()`), which the host offers while a run
holds background work. The first cause ends the session: one log line, `headless session
ended: <cause>`, and the host ended through its handle (`headless.end`). The host
holds a lifeline only this adapter holds, so it ends with the adapter too, by any death,
and no new adapter is started for it (`respawn`).

**What ends it.** `claude`'s exit, seen on the adapter's handle on it (`moxi.proc.Handle`,
taken after the fork and checked against the start time the wrapper read before it, so a
reused pid cannot stand in for it). The adapter closes its binding, which
deregisters the name, and removes its claim socket and claim file. An adapter that dies
first leaves its claim file (an adapter whose watch on `claude` fails keeps it too): a
socket that answers no one under a live `claude` (`claimfile.adapter_gone`). The daemon
sees its connection drop and starts a new adapter for the same session at once
(`respawn`), and the session's next start or prompt does if that one didn't bind; it
takes `claude`'s handle again, reads the claim file and binds the same name: no
relaunch. A respawned adapter serves unbound while the daemon is
away and binds when it returns, and one whose bind is refused keeps the claim file, so
the listener and `moxi comms doctor` say that mail has stopped.
"""

from __future__ import annotations

import logging
import os
import threading
import time

from moxi.proc import Handle, ProcId

from .. import constants, teller
from . import headless as headless_mod
from .claude_shim import DELIVERY_BY, ClaudeShim, takes_report, takes_report_kind

log = logging.getLogger("comms.claude.adapter")

#: The harness name of the endpoints this adapter takes. An endpoint of any other name,
#: one comms has no note for included, is never this launch's.
HARNESS = "claude"

#: How often the adapter looks for its session's endpoint while it has none: once
#: a second.
LOOK_INTERVAL = 1.0
#: How long a wait that timed out pauses before it asks again, in seconds. The digest
#: stays open meanwhile.
WAIT_RETRY = 0.5
#: The `activity` kind of a first look at an idle session (the daemon's `ACTIVITY_LOOK`).
LOOK = "look"
#: The `activity` kind of a later look, after the endpoint's loss, that read the session
#: idle (the daemon's `ACTIVITY_RELOOK`).
RELOOK = "relook"
#: The outcome that settles a digest `handled`.
ANSWER = "answer"
#: The first backoff step of a limit hold with no stated reset, in seconds.
LIMIT_HOLD_FIRST_S = 60.0
#: The longest backoff step of a limit hold with no stated reset, in seconds.
LIMIT_HOLD_MAX_S = 1800.0
#: The steer refusals that fall back to `deliver`: no turn runs to take the text, or the
#: host has no accepted load.
STEER_FALLBACK = ("idle", "loading")
#: The library's refusal for a hand-in it never wrote, or the endpoint's `gone` error.
GONE = "gone"


def _hand_args(fn, ref, senders, report, report_kind=None) -> dict:
    """The keyword arguments of one hand-in. `report` is included when `fn` accepts it."""
    args = {"ref": ref, "by": DELIVERY_BY, "senders": senders}
    if report is not None and takes_report(fn):
        args["report"] = report
        if report_kind == "finding" and takes_report_kind(fn):
            args["report_kind"] = report_kind
    return args


def _moment(epoch: float) -> str:
    """A wall time as the operator reads it."""
    from moxi import times

    return times.moment(epoch)


def _turns_api():
    import moxi_turns

    return moxi_turns


class _Unsent:
    """A digest that could not be handed to an endpoint (it went away under the flush,
    or the hand-in failed): both waits answer `value` at once."""

    id = None

    def __init__(self, value, ref=None):
        self._value = value
        self.ref = ref

    def wait_started(self, timeout):
        return self._value

    def wait_ended(self, timeout):
        return self._value


class Hand:
    """One digest handed to turns: its `ref` (the digest's id as a string), the
    `digest`, the `text`, the `senders` of its messages, whether it went by `steer`, and
    the library's `delivery`. `report` is the invocation id when the digest is one
    granted send, and None for ordinary mail. `boundary` is the shim's one boundary
    digest; a steered digest is not, nor is its fallback `deliver`.

    `turn_id` is the turn that took it, from the `TurnStarted` or `TurnSteered` that
    named its ref; a hand with one is started. `carried` is a started hand kept across
    its endpoint's loss, for the next look to judge."""

    def __init__(self, ref, digest, text: str, delivery, *, steer: bool, senders=(),
                 report: str | None = None, report_kind: str | None = None):
        self.ref = ref
        self.digest = digest
        self.text = text
        self.senders = tuple(senders)
        self.report = report
        self.report_kind = report_kind
        self.delivery = delivery
        self.steer = steer
        self.boundary = not steer
        self.fell_back = False
        self.turn_id: str | None = None
        self.carried = False

    @property
    def started(self) -> bool:
        """Whether a turn took this digest."""
        return self.turn_id is not None

    def __repr__(self) -> str:
        how = "steer" if self.steer else "deliver"
        return f"Hand({self.ref!r}, {how}, {self.delivery!r})"


class ClaudeAdapter(headless_mod.HeadlessEnding):
    """One Claude Code session's comms: the shim's binding, queue and ledger, delivered
    through turns.

    `harness_pid` is the session's root (the wrapper's process; on Linux and macOS
    `claude`, or for a headless launch turns' Claude host, after the exec). `launched`
    and `unplaced` are as in the attributes below. `turns` is the `moxi_turns` API
    (injectable for a test). A headless launch passes its `brief` and `exit_rule`
    (`HeadlessEnding`)."""

    HEADLESS_KIND = "claude"
    log = log

    def __init__(self, shim: ClaudeShim, harness_pid: int, *, turns=None,
                 look_interval: float = LOOK_INTERVAL,
                 idle_poll: float = constants.IDLE_POLL,
                 idle_settle: float = constants.IDLE_SETTLE,
                 wait_retry: float = WAIT_RETRY, clock=time.monotonic,
                 brief: str | None = None,
                 exit_rule: headless_mod.ExitRule | None = None,
                 watch_clock=time.monotonic, headless_tick_s: float = headless_mod.TICK_S,
                 launched=None, unplaced=None):
        self._init_headless(exit_rule, watch_clock=watch_clock, tick_s=headless_tick_s)
        #: A headless launch's brief, handed to the session as its first turn once.
        self.brief = brief
        self._brief_handed = False
        self.shim = shim
        self.harness_pid = int(harness_pid)
        #: `launched()`: the pid of the process the wrapper ran, None until it is known.
        #: The root's own pid where the exec kept it (Linux, macOS).
        self.launched = launched if launched is not None else lambda: self.harness_pid
        #: `unplaced(line)` writes the session's note when the launch's endpoint can't
        #: be told apart (an unnamed resume through a program that runs Claude as its
        #: child); said once.
        self.unplaced = unplaced
        self._unplaced_said = False
        self.turns = turns if turns is not None else _turns_api()
        self.look_interval = look_interval
        self.idle_poll = idle_poll
        self.idle_settle = idle_settle
        self.wait_retry = wait_retry
        self._clock = clock
        #: The endpoint (`moxi_turns.Session`), or None while the session has none.
        self.session = None
        #: Every digest handed and not settled, by ref.
        self.hands: dict[str, Hand] = {}
        #: Whether a turn runs, as the watch last said (and the look's facts).
        self.turn_open = False
        #: Endpoints found (test and log visibility).
        self.looks = 0
        self._stops = None
        self._watch_handle = None
        #: Bumped at each look and each loss, so a watch or a wait of an endpoint that is
        #: gone changes nothing.
        self._generation = 0
        #: One decision at a time: a flush, a settle, a turn end, an endpoint's loss. The
        #: shim's own lock nests inside it.
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._seen = 0
        self._settled_at: float | None = None
        #: The limit hold: its deadline on `self._clock`, its kind and words, the
        #: episode's start (wall seconds), the next backoff step and whether its
        #: notice was told. The episode stays open after its deadline passes.
        self._hold_deadline: float | None = None
        self._hold_kind: str | None = None
        self._hold_words: str | None = None
        self._hold_started: float | None = None
        self._hold_step: float = LIMIT_HOLD_FIRST_S
        self._hold_notified = False
        self._hold_resets_at: float | None = None
        #: The turn the standing hold was armed for, so the same turn's second
        #: report (its delivery's `Ended` and its watch's `TurnEnded`, in either
        #: order) does not arm it again.
        self._hold_armed_turn_id: str | None = None
        #: The last turn whose end was reported to the daemon, by its id. A turn's end
        #: comes twice, from its delivery's `Ended` and its watch's `TurnEnded`, in
        #: either order: the first makes the release point, and a later report of the
        #: same turn settles what is left of it without one (`_settle_reported`). An end
        #: with no id matches nothing. Forgotten with the endpoint (`_drop_endpoint`).
        self._reported_turn_id: str | None = None
        shim.handover = self._handover
        shim.endpoint = False
        if exit_rule is not None:
            # The claim socket's `end` (`moxi comms exit-session`) ends the session.
            shim.claims.on_end = lambda: self.end_headless(headless_mod.EXIT_SESSION)

    @property
    def boundary(self) -> Hand | None:
        """The boundary digest's hand, or None."""
        return next((h for h in self.hands.values() if h.boundary), None)

    # ------------------------------------------------------------------ lifecycle
    def start(self, *, tolerate_offline: bool = False) -> ClaudeAdapter:
        """Bind (the shim's register, which needs no endpoint), then look and tick. A
        daemon that is not there raises, as any failed bind does, unless
        `tolerate_offline` asks the shim to serve unbound until it returns. A headless
        launch's exit watch starts at the bind, before the first look can find the
        session and hand it the brief."""
        self.shim.start(tolerate_offline=tolerate_offline)
        if self.exit_rule is not None:
            self._start_headless()
        for target, name in ((self._look_loop, "look"), (self._idle_loop, "idle")):
            t = threading.Thread(target=target, daemon=True, name=f"comms-claude-{name}")
            t.start()
            self._threads.append(t)
        return self

    def stop(self, *, remove_claim_file: bool = True) -> None:
        """The session ended: give up the stop handler and the watch, close the binding
        (the name deregisters) and remove the claim socket and, by default, the claim
        file."""
        self._stop.set()
        self._headless_wake.set()
        with self._lock:
            held = self._drop_endpoint()
        _close(*held)
        for t in self._threads:
            t.join(timeout=2.0)
        self.shim.stop(remove_claim_file=remove_claim_file)

    def _drop_endpoint(self) -> tuple:
        """Forget the endpoint, under the lock; what to close outside it."""
        held = (self._stops, self._watch_handle, self.session)
        self._stops = self._watch_handle = self.session = None
        self._generation += 1
        # The next endpoint reports only turns open at its look or later, so no end this
        # one reported comes again; its turn ids may come again, for other turns.
        self._reported_turn_id = None
        return held

    # ------------------------------------------------------------------ finding
    def _look_loop(self) -> None:
        while not self._stop.is_set():
            if self.session is None:
                try:
                    self.look()
                except Exception:                                  # noqa: BLE001
                    log.exception("looking for the session's endpoint failed")
            self._stop.wait(self.look_interval)

    def look(self) -> bool:
        """One look for the session's endpoint. True when one was found, its stops
        handled and its watch begun."""
        t = self.turns
        s = self._find()
        if s is None:
            return False
        try:
            # The stop handler is a capability: a session that doesn't offer it takes
            # mail at its turn boundaries only.
            stops = (s.handle_stops(self._on_stop) if "stop-handler" in s.capabilities
                     else None)
        except t.TurnsError as exc:
            log.info("the session's endpoint did not take this adapter as its stop "
                     "handler (%s); looking again", exc)
            _close(s)
            return False
        try:
            watch = s.watch()
        except t.TurnsError as exc:
            log.info("the session's endpoint did not start a watch (%s); looking again", exc)
            _close(stops, s)
            return False
        facts = watch.facts
        with self._lock:
            if self._stop.is_set():
                _close(stops, watch, s)
                return False
            self._generation += 1
            generation = self._generation
            self.session, self._stops, self._watch_handle = s, stops, watch
            self.turn_open = bool(facts.turn_open)
            self.looks += 1
            first = self.looks == 1
            self._learn_session(facts.session_id or s.session_id)
            if facts.turn_number > 0:
                self.shim.note_turned()
            self.shim.notify_endpoint(present=True, takes_steer=self.takes_steer())
            self._judge_carried(facts.turn.turn_id if facts.turn is not None else None)
        threading.Thread(target=self._watch, args=(watch, generation), daemon=True,
                         name="comms-claude-watch").start()
        log.info("found the session's endpoint at %s (session %s, %s)", s.dir,
                 facts.session_id or s.session_id, "a turn runs" if facts.turn_open
                 else "idle")
        if self.exit_watch is not None:
            # The brief is the session's first turn, before any mail: its hand is open
            # before the look below can release a row.
            self._deliver_brief(s)
        if not facts.turn_open:
            # The first look is a release point when the session is idle: a `ready` the
            # session raised before this adapter was watching loses nothing. It is not a
            # turn, so it is no evidence for `turned` and settles nothing. A later look
            # (after a plugin reload or an endpoint crash) follows no `ready`: its
            # `relook` releases unflagged rows only, and `--held` mail waits for a real
            # release point. It goes after the look settled every carried digest and
            # its `turn_ended` was answered, so those digests' rows are rows by then and
            # go with it. A look that reads a turn open sends neither: the rows wait for
            # that turn's end.
            self.shim.notify_activity(LOOK if first else RELOOK)
        return True

    def _find(self):
        """The launch's endpoint by its proofs, or None. Only a Claude endpoint is the
        launch's. Every endpoint read and not taken is closed."""
        t = self.turns
        launched = self.launched()
        if launched is None:
            return None                         # the wrapper hasn't named it yet
        kept = launched == self.harness_pid
        if kept:
            s = _claude(t.find(harness_pid=launched))
            if s is not None:
                return s
        named = self.shim.session_id
        if named:
            return self._by_id(named, launched)
        if kept and not self._unplaced_said:
            below = _claude(t.find(descendant_of_pid=launched))
            if below is not None:
                _close(below)
                self._unplaced_said = True
                log.warning("%s", UNPLACED)
                if self.unplaced is not None:
                    try:
                        self.unplaced(UNPLACED)
                    except Exception:                          # noqa: BLE001
                        log.exception("the session's note could not be written")
        return None

    def _by_id(self, named: str, launched: int):
        """The Claude endpoint that answers `named` and whose harness runs under
        `launched`: every live endpoint is read, so another terminal's session of the same
        id, and an endpoint of another harness, are passed over."""
        found = None
        for s in self.turns.sessions():
            info = s.info
            answers = (info.get("session_id") == named
                       or named in (info.get("earlier") or ()))
            if (found is None and answers and s.harness == HARNESS
                    and _runs_under(s.pid, launched)):
                found = s
            else:
                _close(s)
        return found

    # ------------------------------------------------------------------ headless
    def _deliver_brief(self, s) -> None:
        """Hand the brief to the session as its first turn, `ref="brief"`, once. Its
        hand is a boundary, so no mail goes, steered mail included, while it is open; a
        refusal or loss fails the brief."""
        t = self.turns
        with self._lock:
            if self._brief_handed:
                return
            self._brief_handed = True
            try:
                self.exit_watch.offers_shells = "agents" in s.capabilities
            except t.TurnsError:
                self.exit_watch.offers_shells = False
            self.exit_watch.on_found()
            try:
                d = s.deliver(self.brief or "", ref=headless_mod.BRIEF_REF)
            except Exception as exc:                                 # noqa: BLE001
                log.warning("the hand-in of the brief failed: %s", exc)
                d = _Unsent(t.Lost(f"the hand-in failed: {type(exc).__name__}: {exc}"),
                            headless_mod.BRIEF_REF)
            hand = Hand(headless_mod.BRIEF_REF, None, self.brief or "", d, steer=False)
            self.hands[hand.ref] = hand
            generation = self._generation
        log.info("handed the brief to turns as delivery %s", d.id)
        threading.Thread(target=self._wait, args=(hand, generation), daemon=True,
                         name="comms-claude-wait").start()
        self._headless_wake.set()

    def _brief_failed(self, why: str) -> None:
        """The brief was refused or lost: no turn of it ran, and none will."""
        log.warning("the brief for %s %s", self._headless_who(), why)
        with self._lock:
            self.exit_watch.on_brief_failed(why)
        self._headless_wake.set()

    def _headless_who(self) -> str:
        return (self.shim.claims.claim or {}).get("qualified") or "this session"

    def _headless_identity(self) -> str | None:
        return self.shim.identity

    def _headless_look(self) -> bool:
        return self.shim.notify_activity(LOOK)

    def _headless_daemon(self):
        return self.shim._client

    def _headless_session(self):
        return self.session

    def _judge_carried(self, open_turn: str | None) -> None:
        """At a look, under the lock and before its watch starts: a digest carried
        across the endpoint's loss stays open only when the look reads its own turn open
        (`open_turn`, the open turn's id). Every other one settles `unhandled`, and its
        `turn_ended` goes to the daemon now, which puts its ids back as rows."""
        settled = False
        for ref, hand in list(self.hands.items()):
            if not hand.carried:
                continue
            if open_turn is not None and hand.turn_id == open_turn:
                log.info("digest %s: its turn %s still runs after the endpoint's loss; "
                         "that turn's end settles it", hand.digest, open_turn)
                continue
            del self.hands[ref]
            log.info("digest %s: its turn %s is not running at the look; it is unhandled",
                     hand.digest, hand.turn_id)
            if hand.boundary:
                self.shim._settle_awaiting(failed=True)
            else:
                self.shim.settle_steered(hand.digest, handled=False)
            settled = True
        if settled:
            self.shim._send_turn(hand_in_failed=True)

    def _learn_session(self, session_id) -> None:
        """The session id a look read. The first one this adapter learns is not a new
        session (it changes nothing about `turned`); a later one that differs may hold a
        context, so `note_session` sets `turned`."""
        if not session_id:
            return
        with self.shim._lock:
            first = self.shim.session_id is None
            if first:
                self.shim.session_id = session_id
        if not first:
            self.shim.note_session(session_id)

    def _can_steer(self) -> bool:
        return self._offers_steer() is True

    def _offers_steer(self) -> bool | None:
        """Whether the found session offers `steer`; None with no session, or where its
        capabilities can't be read."""
        s = self.session
        if s is None:
            return None
        try:
            return "steer" in s.capabilities
        except self.turns.TurnsError:
            return None

    def takes_steer(self) -> bool | None:
        """What the shim tells the daemon of the found session (`ClaudeShim.takes_steer`):
        whether it takes a message mid-turn. A headless run takes a steer but reads it at
        its next turn (`headless.reads_steer_at_next_turn`), so it says false; else it is
        `_can_steer`'s answer, None where that can't be read."""
        if headless_mod.reads_steer_at_next_turn(headless=self.exit_rule is not None):
            return False
        return self._offers_steer()

    # ------------------------------------------------------------------ events
    def _watch(self, watch, generation: int) -> None:
        t = self.turns
        reason = "the watch ended"
        try:
            for event in watch:
                if self._stop.is_set() or generation != self._generation:
                    return
                if isinstance(event, t.Gone):
                    reason = event.reason
                    break
                self._on_event(event)
        except Exception as exc:                                     # noqa: BLE001
            log.exception("the watch of the session's endpoint failed")
            reason = f"the watch failed: {type(exc).__name__}: {exc}"
        self._endpoint_gone(generation, reason)

    def _current(self, session_id) -> bool:
        return not session_id or session_id == self.shim.session_id

    def _on_event(self, event) -> None:
        t = self.turns
        if isinstance(event, t.Ready):
            # A start, resume, clear or compaction. A `clear` lowers `turned` for the new
            # id, and empties the debts the running context never saw; the daemon releases
            # held mail by its source.
            with self._lock:
                if event.session_id:
                    self.shim.note_session(event.session_id, event.source)
                with self.shim._lock:
                    gone = self.shim.ledger.session_changed(event.source, event.session_id)
            if gone:
                log.info("ready %s: %d owed repl(ies) left the ledger with the context",
                         event.source, gone)
            self.shim.notify_ready(event.source)
        elif isinstance(event, t.TurnStarted):
            with self._lock:
                self.turn_open = True
                taken = [self.hands[r.ref] for r in event.deliveries if r.ref in self.hands]
                for hand in taken:
                    hand.turn_id = event.turn_id
                refs = [hand.digest for hand in taken if hand.digest is not None]
                if self.exit_watch is not None:
                    self.exit_watch.on_turn_started()
            if self._current(event.session_id):
                self.shim.note_turned()
            latency = self.shim.stall.witness()
            if latency is not None:
                log.info("turn %s started %.2fs after the hand-over (%s)", event.turn_id,
                         latency, ", ".join(f"ref {r.ref}" for r in event.deliveries)
                         or "no delivery")
            self.shim.notify_activity(None, ref=refs or None)
        elif isinstance(event, t.TurnSteered):
            with self._lock:
                hand = self.hands.get(event.delivery.ref)
                if hand is not None:
                    hand.turn_id = event.turn_id
            if hand is not None:
                log.info("turn %s took the steered digest %s", event.turn_id, hand.digest)
                self.shim.notify_activity(None, ref=[hand.digest])
        elif isinstance(event, t.TurnEnded):
            self._turn_ended(event)

    def _turn_ended(self, event) -> None:
        """A turn ended: each digest it names settles from its outcome, and the end is a
        boundary, unless the boundary digest still waits behind it. A turn that ended
        with the model's answer made a request just now, and its `turn_ended` says so
        (`answered`), so the daemon releases held mail without waiting on the
        transcript.

        A digest carried across the endpoint's loss is matched by the event's `turn_id`:
        the endpoint that reports the end never saw its ref.

        A turn whose end a delivery's wait reported first (`_on_result`), by the same
        `turn_id`, makes no second release point: it still clears the open turn and
        feeds the exit watch, and each digest of it that is still open settles marked
        `hand_in_failed` (`_settle_reported`). An event with no `turn_id` is reported as
        any other end.

        A headless session records the brief's turn, and each later turn that ends
        `answer` or `error`, for the launcher (`_record_turn_result`): the outcome the
        host read from the run's result, whatever the turn's tool calls returned."""
        handled = event.outcome == ANSWER
        error = event.error
        is_brief = headless_mod.BRIEF_REF in [r.ref for r in event.deliveries]
        records_turn = brief_completed = False
        with self._lock:
            self.turn_open = False
            if self.exit_watch is not None:
                # Every turn feeds the watch, one Claude Code started itself included.
                self.exit_watch.on_turn_ended(event.outcome, error=error, is_brief=is_brief)
                brief_completed = self.exit_watch.brief_outcome == ANSWER
                records_turn = is_brief or event.outcome in (ANSWER, "error")
                self._headless_wake.set()
            boundary_named = False
            reported = self._end_reported(event.turn_id)
            named = [self.hands.pop(r.ref, None) for r in event.deliveries]
            if event.turn_id is not None:
                named += [self.hands.pop(ref) for ref, h in list(self.hands.items())
                          if h.carried and h.turn_id == event.turn_id]
            named = [hand for hand in named if hand is not None]
            for hand in named:
                log.info("digest %s: its turn ended %s; it is %s", hand.digest,
                         event.outcome, "handled" if handled else "unhandled")
                if hand.boundary:
                    boundary_named = True
                elif not reported:
                    self.shim.settle_steered(hand.digest, handled=handled)
            if handled:
                self._end_limit_episode()
            else:
                self._set_limit_hold(
                    synthetic=getattr(event, "synthetic", False),
                    error_kind=getattr(event, "error_kind", None), error=error,
                    resets_at=getattr(event, "resets_at", None), turn_id=event.turn_id,
                    holds_mail=bool(named))
            if reported:
                # A delivery's wait reported this turn's end already, with its release
                # point: the turn's block is over, and what is left of it settles.
                self.shim._clear_block()
                if self._current(event.session_id):
                    self.shim.note_turned()
                self._settle_reported(named, handled=handled)
            elif boundary_named:
                # The boundary digest's own turn: it settles, and the next one goes in.
                self.shim.on_turn_boundary(failed=not handled, answered=handled)
            elif self.boundary is not None:
                # Another turn ended (the person's, or one the digest waits behind): the
                # digest still awaits its own. The turn's block is over, and the daemon
                # hears of the boundary, which releases its held mail.
                self.shim._clear_block()
                if self._current(event.session_id):
                    self.shim.note_turned()
                self.shim._send_turn(answered=handled)
            else:
                # A boundary with no digest awaiting: it reports what settled, tells the
                # daemon, and hands over what is queued.
                self.shim.on_turn_boundary(answered=handled)
            self._note_reported(event.turn_id)
        if records_turn:
            self._record_turn_result(event.outcome, error,
                                     phase="brief" if is_brief else "later",
                                     brief_completed=brief_completed)

    def _end_reported(self, turn_id) -> bool:
        """Whether the end of the turn `turn_id` went to the daemon already. A missing
        id is never the same turn as another."""
        return turn_id is not None and turn_id == self._reported_turn_id

    def _note_reported(self, turn_id) -> None:
        """The end of the turn `turn_id` went to the daemon, under the lock. An end
        with no id leaves the last one remembered."""
        if turn_id is not None:
            self._reported_turn_id = turn_id

    def _settle_reported(self, hands, *, handled: bool) -> None:
        """Settle the open digests of a turn whose end went to the daemon already,
        under the lock: handled when it ended `answer`, else unhandled. Their
        `turn_ended` is marked `hand_in_failed`, so it releases nothing held and no
        row waiting at the daemon (an owed real boundary goes on it, as on every such
        frame), and a settled boundary digest lets the queue go in as the next one."""
        if not hands:
            return
        boundary = False
        for hand in hands:
            if hand.boundary:
                boundary = True
                self.shim._settle_awaiting(failed=not handled)
            else:
                self.shim.settle_steered(hand.digest, handled=handled)
        self.shim._send_turn(hand_in_failed=True)
        if boundary:
            self.shim._flush()

    # ------------------------------------------------------------------ limit hold
    @property
    def limit_hold(self) -> bool:
        """Whether a limit hold stands (no mail is handed in)."""
        return self._hold_deadline is not None

    def _set_limit_hold(self, *, synthetic, error_kind, error, resets_at,
                        holds_mail: bool, turn_id=None) -> None:
        """Arm the limit hold from a synthetic turn's end, under the lock, before
        any boundary flush. A stated reset in the future is the deadline; a past
        one counts as none stated, as does none, and takes the backoff step. One
        turn arms it once: its delivery's `Ended` and its watch's `TurnEnded`
        both report the same turn, in either order."""
        if not synthetic:
            return
        if (self._hold_deadline is not None and self._hold_started is not None
                and turn_id == self._hold_armed_turn_id):
            return
        self._hold_armed_turn_id = turn_id
        now_wall = time.time()
        if self._hold_started is None:
            self._hold_started = now_wall
            self._hold_step = LIMIT_HOLD_FIRST_S
            self._hold_notified = False
        self._hold_kind = error_kind
        self._hold_words = error
        self._hold_resets_at = resets_at if resets_at and resets_at > now_wall else None
        if self._hold_resets_at is not None:
            self._hold_deadline = self._clock() + (self._hold_resets_at - now_wall)
        else:
            step = min(max(self._hold_step, 0.0), LIMIT_HOLD_MAX_S)
            self._hold_deadline = self._clock() + step
            self._hold_step = min(step * 2 if step else LIMIT_HOLD_FIRST_S,
                                  LIMIT_HOLD_MAX_S)
        self.shim.delivery_hold = True
        log.info("limit hold for %s: kind %s, %s", self.shim.identity or self.shim.name,
                 error_kind, error)
        if holds_mail or self.shim.queue:
            self._notify_limit_hold()

    def _end_limit_episode(self) -> None:
        """A turn ended `answer`: the hold and its episode end, under the lock."""
        self._hold_deadline = None
        self._hold_started = None
        self._hold_resets_at = None
        self._hold_armed_turn_id = None
        self._hold_step = LIMIT_HOLD_FIRST_S
        self._hold_notified = False
        self.shim.delivery_hold = False

    def _notify_limit_hold(self) -> None:
        """Tell the session's directors (else the queue owner) once per episode,
        on a short worker thread. Never carries a message's text."""
        if self._hold_notified or self._hold_started is None:
            return
        self._hold_notified = True
        name = self.shim.identity or self.shim.name or "the session"
        kind = self._hold_kind or "an API error"
        words = f": {self._hold_words}" if self._hold_words else ""
        if self._hold_resets_at is not None:
            when = f"it resets at {_moment(self._hold_resets_at)}"
        else:
            deadline_wall = time.time() + max(self._hold_deadline - self._clock(), 0.0) \
                if self._hold_deadline is not None else time.time()
            when = (f"no reset stated; it tries again at {_moment(deadline_wall)}, "
                    f"backing off to every {LIMIT_HOLD_MAX_S / 60:g} min")
        text = (f"comms holds mail for {name}: its turn ended on {kind}{words} with no "  # noqa: MX7 -- `when` is already a times.moment reading
                f"model request, and {when}. A successful request ends the hold sooner.")  # noqa: MX7 -- `when` is already a times.moment reading
        log.info("%s", text)
        directors = tuple(self.shim.directors or ())
        key = ("limit-hold", str(name), str(int(self._hold_started)))

        def tell() -> None:
            try:
                if directors:
                    teller.tell("comms", "comms-notices", key, directors, text)
                else:
                    teller.tell("comms", "comms-notices", key, None, text,
                                to_queue_owner=True)
            except Exception:  # noqa: BLE001
                log.exception("telling the limit hold for %s failed", name)

        threading.Thread(target=tell, daemon=True, name="comms-limit-hold").start()

    def _hold_expired(self) -> bool:
        """The hold's deadline passed with no turn open: clear the hold (the
        episode stays open) and make one probe or one release point. The probe
        waits for the idle tick's guards (an endpoint, no open headless brief,
        no boundary digest still waiting, no blocked shim); while one fails
        the hold stands and the mail stays queued."""
        if self._hold_deadline is None or self.turn_open:
            return False
        if self._clock() < self._hold_deadline:
            if self.shim.queue:
                self._notify_limit_hold()
            return False
        if (self.session is None or headless_mod.BRIEF_REF in self.hands
                or self.boundary is not None or self.shim.awaiting_completion
                or self.shim.blocked):
            return False
        self._hold_deadline = None
        self._hold_armed_turn_id = None
        self.shim.delivery_hold = False
        if self.shim.queue:
            self.shim.on_turn_boundary(idle=True)
            return self.boundary is not None
        self.shim.notify_activity(LOOK)
        return False

    # ------------------------------------------------------------------ delivery
    def _handover(self, text: str, digest, *, steer: bool = False, senders=(),
                  report: str | None = None, report_kind: str | None = None) -> None:
        """The shim's hand-over: one digest to the endpoint, named by its id, with
        `by="comms"` and its messages' `senders`. `report` is the invocation id of a
        granted send, passed on only when the endpoint's method accepts it. Called
        from a flush, under the adapter's lock. Never raises."""
        t = self.turns
        s = self.session
        ref = None if digest is None else str(digest)
        if s is None:
            d = _Unsent(t.Refused(GONE), ref)
        else:
            try:
                call = s.steer if steer and self._can_steer() else s.deliver
                d = call(text, **_hand_args(call, ref, senders, report, report_kind))
            except Exception as exc:                                 # noqa: BLE001
                log.warning("the hand-in of digest %s failed: %s", digest, exc)
                d = _Unsent(t.Lost(f"the hand-in failed: {type(exc).__name__}: {exc}"), ref)
        hand = Hand(ref, digest, text, d, steer=steer, senders=senders, report=report,
                    report_kind=report_kind)
        log.info("handed digest %s to turns by %s as delivery %s", digest,
                 "steer" if steer else "deliver", d.id)
        self.hands[ref] = hand
        threading.Thread(target=self._wait, args=(hand, self._generation), daemon=True,
                         name="comms-claude-wait").start()

    def _live(self, hand: Hand, generation: int) -> bool:
        return (not self._stop.is_set() and generation == self._generation
                and self.hands.get(hand.ref) is hand)

    def _wait(self, hand: Hand, generation: int) -> None:
        """Wait for a hand-in's value on its own thread. A steer waits for its start
        first: refused `idle` or `loading` it falls back to `deliver`, once; taken, it
        waits for its turn's end. An unknown outcome is waited on, never replayed; a
        timeout keeps the digest open and waits again."""
        t = self.turns
        while True:
            d = hand.delivery
            try:
                if hand.steer and not hand.fell_back:
                    value = d.wait_started(None)
                    if isinstance(value, t.Refused) and value.reason in STEER_FALLBACK:
                        if self._fall_back(hand, generation, value.reason):
                            continue
                        return
                    if isinstance(value, t.Started):
                        value = d.wait_ended(None)
                else:
                    value = d.wait_ended(None)
            except TimeoutError:
                if not self._live(hand, generation):
                    return
                self._stop.wait(self.wait_retry)
                continue
            except Exception as exc:                                 # noqa: BLE001
                log.exception("waiting on digest %s failed", hand.digest)
                value = t.Lost(f"the wait failed: {type(exc).__name__}: {exc}")
            break
        self._on_result(hand, value, generation)

    def _fall_back(self, hand: Hand, generation: int, reason: str) -> bool:
        """A steer refused `idle` or `loading`: `deliver` the same text with the same
        ref, `by`, senders and report, once. False when the hand settled or the endpoint
        went meanwhile."""
        t = self.turns
        with self._lock:
            if not self._live(hand, generation):
                return False
            s = self.session
            log.info("the steer of digest %s was refused %s; delivering it instead",
                     hand.digest, reason)
            try:
                hand.delivery = s.deliver(
                    hand.text, **_hand_args(s.deliver, hand.ref, hand.senders,
                                            hand.report, hand.report_kind))
            except Exception as exc:                                 # noqa: BLE001
                hand.delivery = _Unsent(t.Lost(f"the hand-in failed: {type(exc).__name__}: "
                                               f"{exc}"), hand.ref)
            hand.fell_back = True
        return True

    def _on_result(self, hand: Hand, result, generation: int) -> None:
        """A hand-in's value from its wait. `Ended` settles it from the outcome, from any
        generation: the turn did end. The first report of a turn's end, this or its
        watch's `TurnEnded`, is its release point; a later one of the same `turn_id`
        settles with none (`_settle_reported`). A started hand's other values do not
        settle it: it stays open for its turn's end, and a loss goes to
        `_endpoint_gone`, which carries it (and changes nothing when the watch's `Gone`
        came first)."""
        t = self.turns
        with self._lock:
            if self.hands.get(hand.ref) is not hand:
                return                 # settled already, by its turn's end on the watch
            reason = getattr(result, "reason", "")
            gone = ((isinstance(result, t.Lost) and not result.untied)
                    or (isinstance(result, t.Refused) and reason == GONE))
            if hand.started and not isinstance(result, t.Ended):
                log.info("digest %s %s (%s) after turn %s took it; it waits for that "
                         "turn's end", hand.digest, "was refused"
                         if isinstance(result, t.Refused) else "was lost", reason,
                         hand.turn_id)
            else:
                del self.hands[hand.ref]
                if isinstance(result, t.Ended):
                    handled = result.outcome == ANSWER
                    turn_id = getattr(result, "turn_id", None)
                    log.info("digest %s: its turn ended %s; it is %s", hand.digest,
                             result.outcome, "handled" if handled else "unhandled")
                    if handled:
                        self._end_limit_episode()
                    else:
                        self._set_limit_hold(
                            synthetic=getattr(result, "synthetic", False),
                            error_kind=getattr(result, "error_kind", None),
                            error=getattr(result, "error", None),
                            resets_at=getattr(result, "resets_at", None),
                            turn_id=turn_id, holds_mail=True)
                    if self._end_reported(turn_id):
                        # Its turn's end went out already (the watch's, or another
                        # delivery's of the same turn): it settles with no release point.
                        self._settle_reported([hand], handled=handled)
                    elif hand.boundary:
                        self.shim.on_turn_boundary(failed=not handled, answered=handled)
                    else:
                        self.shim.settle_steered(hand.digest, handled=handled)
                        self.shim._send_turn(answered=handled)
                    self._note_reported(turn_id)
                    return
                refused = isinstance(result, t.Refused)
                if hand.ref == headless_mod.BRIEF_REF and self.exit_watch is not None:
                    self._brief_failed(f"{'refused' if refused else 'lost'}: {reason}")
                else:
                    log.info("digest %s %s (%s): it is unhandled", hand.digest,
                             "was refused" if refused else "was lost", reason)
                if hand.boundary:
                    self.shim._complete_turn(failed=True, hand_in_failed=True)
                else:
                    self.shim.settle_steered(hand.digest, handled=False)
                    self.shim._send_turn(hand_in_failed=True)
        if gone:
            self._endpoint_gone(generation, f"digest {hand.digest}: {reason}")

    def _endpoint_gone(self, generation: int, reason: str) -> None:
        """The endpoint went away while `claude` may live (a reload, a crash): settle
        every open digest whose turn has not started `unhandled`, carry the started ones
        for the next look to judge, tell the daemon, and look again."""
        with self._lock:
            if generation != self._generation or self.session is None:
                return
            held = self._drop_endpoint()
            self.turn_open = False
            settled = [h for h in self.hands.values() if not h.started]
            for hand in self.hands.values():
                hand.carried = hand.started
            self.hands = {ref: h for ref, h in self.hands.items() if h.started}
            if self.exit_watch is not None and any(
                    hand.ref == headless_mod.BRIEF_REF for hand in settled):
                self._brief_failed(f"lost: the session's endpoint went away ({reason})")
            for hand in settled:
                if hand.boundary:
                    self.shim._settle_awaiting(failed=True)
                else:
                    self.shim.settle_steered(hand.digest, handled=False)
            if settled:
                self.shim._send_turn(hand_in_failed=True)
            self.shim._clear_block()
            self.shim.notify_endpoint(present=False)
        _close(*held)
        if not self._stop.is_set():
            log.info("the session's endpoint went away (%s); looking again", reason)

    # ------------------------------------------------------------------ the stop handler
    def _on_stop(self, facts) -> str | None:
        """The stop handler's answer at a Stop: the shim's reply check. A reminder holds
        the turn open; None lets it end. A fact the harness did not give stays missing,
        and a missing fact lets the turn end (`ClaudeShim.on_stop`)."""
        fields = {}
        if facts.stop_hook_active is not None:
            fields["stop_hook_active"] = facts.stop_hook_active
        if facts.task_types is not None:
            fields["task_types"] = list(facts.task_types)
        if facts.crons is not None:
            fields["crons"] = facts.crons
        decision = self.shim.on_stop(fields)
        if decision.block:
            self.shim.mark_blocked(decision.names)
            return decision.block
        return None

    # ------------------------------------------------------------------ idle
    def _idle_loop(self) -> None:
        while not self._stop.wait(self.idle_poll):
            try:
                self.tick()
            except Exception:                                      # noqa: BLE001
                log.exception("the idle check failed")

    def tick(self) -> bool:
        """One check. True when it handed a digest over.

        Mail sent to steer while a turn runs, on a session that can steer, goes into that
        turn at once (`ClaudeShim.flush_interrupt`).

        An idle session with mail queued is standing at a boundary: once the queue has
        stopped growing for `idle_settle`, the queue goes in as one digest, through the
        same flush a turn end uses. It is not a turn end: it sets no `turned` and its
        notify carries no `kind`, so it releases nothing held.

        First, before the limit hold can end the check, the shim settles what the daemon
        handed again of what the launch has in hand (`ClaudeShim.reopen`), outside this
        adapter's lock: a turn's end that comes meanwhile is read where it lands."""
        self.shim.reopen()
        with self._lock:
            shim = self.shim
            if self._hold_deadline is not None:
                # A limit hold hands nothing in, plain mail or mail sent to steer alike,
                # until its deadline passes with no turn open.
                if not self.turn_open and self._clock() >= self._hold_deadline:
                    return self._hold_expired()
                if shim.queue:
                    self._notify_limit_hold()
                return False
            if (self.session is None or not shim.queue
                    or headless_mod.BRIEF_REF in self.hands):
                # Nothing goes, steered mail included, while a headless brief is open.
                self._settled_at = None
                self._seen = len(shim.queue)
                return False
            if self.turn_open and shim.has_interrupt() and self._can_steer():
                return shim.flush_interrupt() is not None
            if (self.boundary is not None or shim.awaiting_completion
                    or self.turn_open or shim.blocked):
                self._settled_at = None
                self._seen = len(shim.queue)
                return False
            queued = len(shim.queue)
            now = self._clock()
            if queued != self._seen or self._settled_at is None:
                self._seen, self._settled_at = queued, now
                return False
            if now - self._settled_at < self.idle_settle:
                return False
            self._settled_at = None
            shim.on_turn_boundary(idle=True)
            return self.boundary is not None


def _close(*things) -> None:
    """Close each of a stop handler, a watch and a session that is not None; a close
    that fails changes nothing."""
    for thing in things:
        if thing is None:
            continue
        try:
            thing.close()
        except Exception:                                          # noqa: BLE001
            log.debug("closing %r failed", thing, exc_info=True)


# --------------------------------------------------------------------------- the process

#: The line an adapter writes once, to its log and the session's note, when an unnamed
#: resume's program runs Claude as its child, so no proof names the launch's endpoint.
UNPLACED = ("comms can't tell which session is this launch's: resume it by id, or point "
            "--claude at the program itself")


def _claude(s):
    """`s` when it is a Claude endpoint; else None, `s` closed."""
    if s is None or s.harness == HARNESS:
        return s
    _close(s)
    return None


def _runs_under(pid, ancestor: int) -> bool:
    """Whether `pid` is `ancestor` or runs under it, by the walk up through the core's
    process reader (a gone parent, or one newer than its child, is the walk's top)."""
    from ..membership import DEFAULT_PROC

    if not isinstance(pid, int):
        return False
    return any(p == ancestor for p, _ in DEFAULT_PROC.ancestry(pid))


def wait_for_exit(handle: Handle, stop: threading.Event | None = None) -> None:
    """Block until the process `handle` names has ended, or `stop` is set."""
    while not (stop is not None and stop.is_set()):
        if handle.wait(0.5):
            return


def ended(handle: Handle) -> bool:
    """Whether the process `handle` names has ended, without waiting."""
    return handle.ended()


def watch_root(root: ProcId | None, ready_fd: int) -> Handle | None:
    """The adapter's handle on the session's root, `root` as the wrapper read it before
    the fork. It is taken here, after the fork, in the process that waits on it (macOS's
    kqueue is not inherited across a fork), and the root's start time is checked after
    it is taken, so a reused pid never stands in for the root. None, after the wrapper
    is told `FAILED` on `ready_fd`, when it can't be taken: the root has ended, or the
    system gives no handle."""
    from .word import FAILED, teller

    try:
        if root is None:
            raise ProcessLookupError("the wrapper could not read its own start time")
        return Handle.open(root.pid, root.started)
    except OSError as exc:
        teller(ready_fd)(FAILED, f"its process could not be watched: {exc}")
        return None


def serve(shim: ClaudeShim, harness_pid: int, harness_fd: Handle, *, say=None,
          turns=None, respawned: bool = False, brief: str | None = None,
          exit_rule: headless_mod.ExitRule | None = None, launched=None,
          unplaced=None, leave: threading.Event | None = None) -> int:
    """The adapter process's life: bind, give the wrapper its word, deliver until
    `claude` ends, close.

    `say(code, reason)` gives the wrapper its word (`adapters.word`): `BOUND` once the
    name is bound and the claim socket listens, so the wrapper can exec `claude`. A bind
    the daemon refused (the name held by another session, or reserved) or failed, or a
    daemon that is not there, is said with its reason, and the wrapper ends the launch
    before `claude` starts. Once bound, the supervisor binds again whenever the daemon
    comes back from an outage.

    `harness_fd` is a handle (`moxi.proc.Handle`) on the session's root, the wrapper's
    own process, which becomes `claude` at its exec on Linux and macOS. `launched` and
    `unplaced` go to the `ClaudeAdapter`. A wrapper that gave up waiting has ended, so this adapter serves nobody: it
    ends without binding when the wrapper is gone before the bind starts, and when its
    `BOUND` can't be delivered (`say` returns False) it lets go of the name and ends
    with `moxi.exit.TEMPFAIL`, before it delivers anything. A `say` that returns
    nothing counts as delivered.

    A launch that carries comms' tools has the session's token in this process's
    environment: the shim keeps its hash (the value leaves the environment) and registers
    it after every bind, the first before `BOUND` is said, so `claude` starts after it.
    The form of layer one the session was taught is read first, while the token is still
    there to show it.

    A headless launch (`exit_rule` and `brief`) starts its exit watch at the bind, hands
    the brief in at the first look, and ends the host on the first cause
    the watch fires (`headless.end`, on `harness_fd`): one log line, `headless session
    ended: <cause>`, and the host ended through its handle. A host that ends first gets the line with
    cause `host-ended`.

    `respawned` is a new adapter for a session whose adapter is gone while `claude` runs
    (`respawn`). Nobody waits to exec anything on its word: comms' listener reads it if
    it comes in time, and an undelivered `BOUND` changes nothing. A daemon that is not
    there is no failure (the supervisor binds when it returns, as an MCP shim respawned
    by Claude Code did), said as `OFFLINE`. A bind that fails keeps the claim file, since
    `claude` still runs and the file is how its session learns that mail has stopped.

    `leave`, a joined session's (`joined`), is set when the session leaves comms: the
    adapter then lets the name go, removes its claim file and ends while `claude` runs."""
    from moxi import exit as moxi_exit

    from ..context import gets_start_text, layer_one_form, leaves_start_text_out
    from .binding import ToolToken
    from .word import BOUND, OFFLINE, exit_of, word_for

    say = say or (lambda code, reason="": None)
    if ended(harness_fd):
        log.info("the wrapper of claude pid %d ended before the bind; nothing to serve",
                 harness_pid)
        return moxi_exit.TEMPFAIL
    if shim.tool_token is None:
        shim.layer_form = layer_one_form(os.environ)
        shim.tool_token = ToolToken.from_env()
    # Read from the session's environment, which a respawned adapter and the Windows one
    # are started with too.
    shim.without_start_text = not gets_start_text(
        off=leaves_start_text_out(os.environ), harness=HARNESS, writes_layer_one=False)
    adapter = ClaudeAdapter(shim, harness_pid, turns=turns, brief=brief,
                            exit_rule=exit_rule, launched=launched, unplaced=unplaced)
    adapter.on_headless_end = lambda cause, waiting, why: headless_mod.end(
        harness_fd, cause, waiting=waiting, why=why, say=log.info)
    try:
        adapter.start(tolerate_offline=respawned)
    except Exception as exc:                                  # noqa: BLE001
        log.warning("the %s of this session failed: %s",
                    "respawn" if respawned else "launch", exc)
        word = word_for(exc)
        say(word, str(exc))
        shim.stop(remove_claim_file=not respawned)
        return exit_of(word)
    if respawned:
        if shim.offline:
            say(OFFLINE, "the comms daemon is not running; this adapter binds when it "
                         "returns")
        else:
            say(BOUND)
    elif say(BOUND) is False:
        log.warning("the wrapper of claude pid %d stopped waiting before the bind was "
                    "answered; letting the name go", harness_pid)
        adapter.stop(remove_claim_file=True)
        return moxi_exit.TEMPFAIL
    log.info("%sadapter for claude pid %d is up (pid %d)",
             "respawned " if respawned else "", harness_pid, os.getpid())
    claude_ended = left = False
    try:
        wait_for_exit(harness_fd, leave)
        left = leave is not None and leave.is_set()
        claude_ended = not left
    finally:
        if left:
            log.info("this session left comms; letting the name go")
        elif claude_ended:
            log.info("claude pid %d has ended; closing this session's comms", harness_pid)
            adapter.note_host_ended()
        else:
            # The claim file stays: it is how the session and doctor learn that this
            # session's mail has stopped (`claimfile.adapter_gone`).
            log.error("this adapter is ending while claude pid %d runs: its mail stops "
                      "until a new one binds", harness_pid)
        adapter.stop(remove_claim_file=claude_ended or left)
    return 0


__all__ = ["ClaudeAdapter", "Hand", "LIMIT_HOLD_FIRST_S", "LIMIT_HOLD_MAX_S", "LOOK_INTERVAL",
           "UNPLACED", "WAIT_RETRY", "ended", "serve", "wait_for_exit", "watch_root"]
