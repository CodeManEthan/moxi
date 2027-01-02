"""The adapter body shared by comms wrappers that run on a turns host: one process per
launched identity.

This lives OUTSIDE the daemon: the adapter is an **ordinary daemon-socket client**, and
**its socket connection is the liveness anchor -- its death is its deregistration**. The
daemon stays a pure router with no child supervision.

The session itself is turns': a wrapper (`hosted_wrapper`) binds the name through a
concrete subclass of `HostedAdapter`, forks it, and execs or spawns turns' host for that
harness, which owns the underlying process, starts the session, wires hooks and reaps
its children when the session ends. On Linux and macOS the exec keeps the wrapper's pid,
so the adapter finds the session with `turns.wait_ready` on that `harness_pid`, and that
process is the root of the claim. On Windows the wrapper stays as the root and starts
the host through its launcher; the adapter asks the subclass's `find_launched` callback
for the host pid under that launcher before waiting for it to be ready. comms reaches
the session only through turns' public API. What this process owns:

  * one registration on the daemon socket for the roster identity, and the claim socket
    it stamps into that environment;
  * the session record, written through the concrete adapter's `_record_write` hook
    once the session names its id;
  * the queue, the digests and the owed ledger. Each digest is handed to turns named by
    its digest id as its `ref`;
  * the stop handler: at each Stop turns asks `on_stop`, which runs the reply check
    (`HarnessAdapter.reply_check`) and answers the reminder text, which holds the turn
    open, or None.

**A resume or clear.** A launch starts a new session unless it is told to resume one
(`--resume`). Told to resume session T, every report the adapter makes describes T as
resumed, once: a register before the session is found gives `session_id` T with
`new_session: false`; once found, the launch reports one `ready` with `SOURCE_RESUME`,
the owed ledger hears that T resumed, and the session record names T. turns raises its
own `Ready` for that first load, `resume`, or `startup` when T has had no turn yet; when
the watch gives it, it is not reported a second time. That ready also says whether T has
had a turn, so a resumed launch leaves `turned` out of its reports until it comes: T may
have been opened and never turned. A host that ends before it has loaded T ends the
launch, and the binding with it, as a failed first start does. A `Ready` with
`SOURCE_CLEAR` adopts the new session id (`_adopt_clear`), writes its record, resets
turn state and reports that cycle once.

**Delivery.** Plain mail goes one digest at a time, at turn boundaries only: while no
turn runs, by `deliver` with `ref`, which starts a turn. Mail that arrives while a turn
runs waits in the queue for that turn's end, and goes as one digest then. Every digest,
by `deliver` or `steer`, carries `by="comms"` and the names of its messages' senders
(`digest_senders`), which the session's `prompt` listeners read as the prompt's
`delivery_by` and `delivery_senders`. The brief of a headless launch is not mail and
carries neither.

**Mail sent to steer.** A queued message sent to steer, while a turn runs on a session
that offers `steer`, goes at once: one digest of the mail sent to steer alone, its frame
lines marked `[steered]`, by `steer` with `ref`. A steer refused `idle` (the
turn ended between the check and the call) or `loading` falls back to `deliver` with the
same text, ref and senders, once; turns runs the text once whichever way the race went.
Where the launch says who may steer the agent (`steered_by`), any other sender's message
is ordinary mail from then on and waits for the turn's end, unmarked.

**comms' tools.** A launch the daemon serves comms' tools for carries the session's
token (`MOXI_COMMS_MCP_TOKEN`), and this adapter registers its hash after every bind
(`binding.ToolToken`), the first before it says bound, so the host normally starts after
it. A session whose MCP server failed at its start (a connect before the registration
got a 401) keeps it failed until the server list is reloaded. So after each registration
the daemon answers `served: true`, the adapter calls the host's `mcp.reload` (turns'
`Session.mcp_reload`): after the first as soon as `find_session` hands it the session,
and after each rebind. Only a host whose hello lists `mcp-token` offers it. The call can
take twice the host's 10 s settle when it waits behind a settle already under way, so it
gets `RELOAD_WAIT`, and it runs on a thread of its own: a slow reload holds up no
delivery.

**Settling.** The ack is the end of the turn that took the digest. turns' `turn.ended`
names every delivery the turn took, the opening one and each steered one, by ref:

    turn ended answer                  handled: the daemon deletes its rows; a limit
                                       hold and its episode end, and the count of
                                       failed turns clears
    turn ended error                   unhandled: the daemon hands it again later; the
                                       second such turn in a row arms a limit hold
    turn ended synthetic               unhandled, and a limit hold stands at once
    turn ended otherwise               unhandled: the daemon hands it again later

**The limit hold** (`limit_hold`). While a session's model fails, every hand-in fails at
once, and a failed turn's end is a release point for the other mail that waits. So a
turn that took mail and ended `error` counts, and the second in a row, with no turn that
ended `answer` between them, arms the hold; a turn that took no mail and ended `error`
neither counts nor clears the count. A turn whose end turns marks synthetic (the model
made no request: a usage limit) arms it at once, whoever began the turn. `aborted` and
`refusal` arm nothing, nor does a hand-in that was refused or lost. While the hold
stands nothing is handed in, mail sent to steer included: the mail waits in the queue,
its rows handed to this binding, and a daemon restart hands them to the new binding,
which waits the same way. It ends when any turn ends `answer`, the person's own typed
turn too, or when its deadline passes (the stated `resets_at` when it is in the future,
else a step of 60 s that doubles to 30 minutes, on `watch_clock`) while no turn runs
and nothing is in hand: then the queue goes in as one digest, or, with nothing queued,
a `look` releases the waiting rows. The episode stays open until a turn ends `answer`:
however the hold was first armed, each further turn that took mail and ended `error`
arms it again at the next step. The session's directors, else the queue owner, are told once per episode.

What a hand-in's own outcome does before a turn names it:

    taken (Started)                    nothing yet: its turn's end settles it
    Refused idle/loading, a steer      one `deliver` with the same text and ref
    Refused (any other reason)         unhandled at once: the text never went in
    unknown (no id, no value)          waited on: the library resolves it by ref; a
                                       timeout keeps the digest open and waits again
    Lost                               unhandled at once: no turn will name it

An unanswered hand-in is never put back in the queue: the text may already be in a
turn. The session's end (the window closed, or the host failed) settles every open
digest `unhandled` and ends the launch.

**A headless launch** (`--headless`) carries a brief and an exit rule
(`headless.ExitRule`). Its claim records `headless` and `exit`, and its claim socket
answers `end` (`moxi comms exit-session`). From the bind an `ExitWatch` counts the ready
bound and `after=`; once the session is found, its first act is delivering the brief
with `ref="brief"`, and mail waits for that turn's end, steered mail included. The watch
is fed every turn event and, on a tick of `headless.TICK_S` while no turn runs, the
reads it asks for: for `done`, a `look` (a release point of its own) and then the
daemon's `agents` answer once the turn's settle window has closed; for `cold`, the
daemon's `session` read of its own name; and, before an automatic cause fires, the
session's busy count (`Session.agents()`) where the host offers `agents`. The first
cause ends the session: one log line, `headless session ended: <cause>`, and the host
ended through its handle (`headless.end`).

The digest itself uses the shared `render_digest` / `frame_line` format -- one
attributed frame line per message, the routing line already stripped by the daemon -- so
the model sees the same digest shape across harnesses, directive standing for the
roster's declared `directors` included. A session that never got comms' start text,
as its agent says (`without_start_text`), reads `delivered.INFO_LINE` under each message
that isn't a directive, in a running turn as at a turn's end.
"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

from . import headless as headless_mod
from . import limit_hold as limit_hold_mod
from .headless import ANSWER
from .claude_shim import (DELIVERY_BY, digest_senders, first_hand, invocation_of,
                          lower_barred_interrupts, render_digest, report_kind_of,
                          takes_report, takes_report_kind)
from .harness import (FLUSH_RETRY, SOURCE_CLEAR, SOURCE_COMPACT, SOURCE_RESUME,
                      SOURCE_STARTUP, HarnessAdapter, launch_stamp)

WAIT_RETRY = 0.5
STEER_FALLBACK = ("idle", "loading")
FIND_STEP = 2.0
MCP_TOKEN_CAPABILITY = "mcp-token"
RELOAD_WAIT = 25.0
RELOAD_JOIN = 2.0
#: The outcome of a turn that failed, which counts toward the limit hold when the turn
#: took mail.
ERROR = "error"
#: How many turns in a row that took mail and ended `error` arm the limit hold.
FAILED_TURNS_TO_HOLD = 2
#: The outcomes that arm no limit hold, marked synthetic or not.
HOLDS_NOTHING = ("aborted", "refusal")
#: What the hold's notice says of a hold the turns in a row armed.
IN_A_ROW = "in a second turn in a row that took mail"


def _turns_find(harness_pid: int, timeout: float):
    """turns' session of the host process `harness_pid`, once its first load is accepted.
    Imported at the call: `import moxi_turns` loads nothing."""
    import moxi_turns as turns

    return turns.wait_ready(harness_pid=harness_pid, timeout_s=timeout)


class HostGone(RuntimeError):
    """The host process ended before its session was ready."""


class HandInFailed:
    """The value of a hand-in that raised, or of a wait that failed: read as lost."""

    def __init__(self, reason: str):
        self.reason = reason

    def __repr__(self) -> str:
        return f"HandInFailed({self.reason!r})"


class _Unsent:
    """A digest that could not be handed to the session (the call raised): its wait
    answers `value` at once."""

    id = None

    def __init__(self, value, ref=None):
        self._value = value
        self.ref = ref

    def wait_started(self, timeout):
        return self._value


def _hand_args(fn, ref, senders, report, report_kind=None) -> dict:
    """The keyword arguments of one hand-in. `report` is included when `fn` accepts it."""
    args = {"ref": ref, "by": DELIVERY_BY, "senders": senders}
    if report is not None and takes_report(fn):
        args["report"] = report
        if report_kind == "finding" and takes_report_kind(fn):
            args["report_kind"] = report_kind
    return args


class Hand:
    """One digest handed to turns: its `ref` (the digest's id as a string), the
    `digest`, its message `ids`, the `text`, the `senders` of its messages, whether it
    went by `steer`, and the library's `delivery` (None while the hand-in call runs).
    `report` is the invocation id when the digest is one granted send, and None for
    ordinary mail. A digest that went by `deliver` is the boundary digest; a steered
    one is not, nor is its fallback. The headless brief's hand has no senders."""

    def __init__(self, ref: str, digest, ids, text: str, *, steer: bool, senders=(),
                 report: str | None = None, report_kind: str | None = None):
        self.ref = ref
        self.digest = digest
        self.ids = tuple(ids)
        self.text = text
        self.senders = tuple(senders)
        self.report = report
        self.report_kind = report_kind
        self.steer = steer
        self.delivery = None
        self.fell_back = False

    @property
    def boundary(self) -> bool:
        return not self.steer

    def __repr__(self) -> str:
        how = "steer" if self.steer else "deliver"
        return f"Hand({self.ref!r}, {how}, {self.delivery!r})"


class HostedAdapter(headless_mod.HeadlessEnding, HarnessAdapter):
    """One identity: the daemon binding, the queue, the digests in flight and the stop
    handler, over the turns session of the thread this launch started or resumed."""

    KIND = ""
    HEADLESS_KIND = ""
    #: The harness name of the session this adapter takes. A session of any other name,
    #: one comms has no note for included, is never the launch's.
    HARNESS = ""
    STATE_NOUN = "session record"
    QUIET_OFFLINE_ON_STOP = True   # a wrapper stopping closed it: nothing to say
    HOLDS_UNTIL_TURN_ENDS = True   # a digest's ids are held until its turn ends
    log = logging.getLogger("comms.hosted")

    def __init__(self, agent, *, socket_path=None, find=None,
                 harness_pid: int | None = None, claim_socket=None, alive=None,
                 on_bound=None, autoreconnect: bool = True, backoff=None,
                 status_sink=None, clock=time.time, comms_path: str | None = None,
                 comms_path_class: str | None = None,
                 layer_one: bool = True, exit_hook=None, wait_retry: float = WAIT_RETRY,
                 find_step: float = FIND_STEP, wait_when_held: bool = True,
                 resume: str | None = None, brief: str | None = None,
                 exit_rule: headless_mod.ExitRule | None = None,
                 watch_clock=time.monotonic, headless_tick_s: float = headless_mod.TICK_S,
                 launched=None, find_launched=None):
        #: The session's root and the claim's root. None in a test that hands in its own
        #: `find`.
        self.harness_pid = harness_pid
        #: Windows: `launched()`, the pid of the host's launcher the wrapper started, None
        #: until the wrapper names it. None where the exec kept the pid: the host is the
        #: root.
        self.launched = launched
        #: `find_launched(launched_pid)`: the host under a platform launcher.
        self._find_launched = find_launched
        #: The host's pid as its endpoint records it, once known.
        self.host_pid = None if launched is not None else harness_pid
        #: A headless launch's exit rule (`HeadlessEnding`), and its brief; None for a
        #: launch with a person. Set before the base builds the claim, which records them.
        self._init_headless(exit_rule, watch_clock=watch_clock, tick_s=headless_tick_s)
        self.brief = brief
        self._claim_socket = claim_socket
        self.WAIT_WHEN_HELD = wait_when_held
        super().__init__(agent, socket_path=socket_path, autoreconnect=autoreconnect,
                         backoff=backoff, status_sink=status_sink, clock=clock,
                         exit_hook=exit_hook)
        #: `find(harness_pid, timeout)`: turns' `wait_ready(harness_pid=)`, or what a
        #: test hands in.
        self._find = find or _turns_find
        #: Whether the host still runs; the look for its session stops when it does not.
        self._alive = alive or (lambda: True)
        #: Called once the bind has been tried and the claim socket listens, before the
        #: look for the session: the wrapper execs the host then.
        self._on_bound = on_bound
        self.wait_retry = wait_retry
        self.find_step = find_step
        self.comms_path = comms_path
        self.comms_path_class = comms_path_class
        #: Whether the thread was given layer one (the wrapper's instructions file), so
        #: the thread record carries its hash.
        self.layer_one = layer_one
        #: The thread this launch was told to resume, or None: it starts a new one.
        self.resume = resume or None
        #: Whether the watch may still give turns' ready for the first load of a resumed
        #: thread, which the launch reported itself (`start_port`).
        self._first_resume_unseen = False

        #: The turns session of this launch's thread, once launched.
        self.session = None
        self.thread_id: str | None = None
        self.turn_open = False
        self.active_turn_id: str | None = None
        self._stops = None
        self._watch_handle = None
        #: Whether the log has said the session found is another harness's.
        self._other_harness_said = False
        self._watcher: threading.Thread | None = None
        #: Why the session ended (`Gone`), once it has.
        self.gone_reason: str | None = None
        self.gone = threading.Event()
        #: Every digest handed to turns and not settled, by ref.
        self.hands: dict[str, Hand] = {}
        #: The turn the reply reminder holds open, while it does.
        self._blocked_turn: str | None = None
        #: Whether a turn of this launch's thread has ended (the cache clock's `turned`).
        #: A new thread starts False. A resumed thread is None, not known, until turns'
        #: ready for a load says whether it has had a turn: `startup` for a thread with
        #: none yet (turns opens a thread with an injected item, not a turn), and any
        #: other source for one that has had turns.
        self._own_turned: bool | None = False if self.resume is None else None
        #: Which launch wrote the thread record: `<pid>@<UTC start>`.
        self.launch = launch_stamp()
        #: What the thread record says the thread was born with (layer one's hash).
        self._born_with: dict = {}
        #: A registration the daemon answered `served: true` whose `mcp.reload` has not
        #: been sent yet, and the thread that sends it, while one runs.
        self._reload_owed = False
        self._reloader: threading.Thread | None = None
        #: Each `mcp.reload` answer, in order (log and test visibility).
        self.reloads: list = []
        #: The limit hold (`limit_hold.LimitHold`), its deadline on `watch_clock`, and
        #: the turns in a row that took mail and ended `error` since the last turn that
        #: ended `answer`.
        self._hold = limit_hold_mod.LimitHold(
            log=self.log, name=lambda: self.identity or self.agent.qualified,
            directors=self._directors, clock=watch_clock)
        self._failed_turns = 0

    # ------------------------------------------------------------------ the clock's evidence
    def cache_source(self) -> str | None:
        """Where this session writes its cache, when it has one."""
        return None

    def _born_with_record(self) -> dict:
        """Fields fixed when the hosted session is first found."""
        return {}

    def _record_write(self, session_id: str, born_with: dict) -> None:
        """Write the concrete adapter's session record."""
        raise NotImplementedError

    def session_report(self, *, register: bool) -> dict:
        """The thread id, its sessions root and `turned`; on `register`, `new_session`;
        and, once the session is found, `takes_steer` (`takes_steer`, left out while it
        can't be told).

        A launch not told to resume a thread starts its own, so a `register` before the
        launch reports `new_session: true`: the thread that follows is this launch's own
        creation. A launch told to resume thread T reports T from its first `register`,
        `new_session: false`, before the session is found. A `register` that holds the
        launch's thread (a daemon reconnect inside the launch) reports it,
        `new_session: false`. `turned` is false until a turn of a new thread ends. A
        resumed thread's `turned` is left out until turns' ready for a load says whether
        the thread has had a turn, since a thread can be resumed before its first turn;
        the daemon reads a left-out `turned` of a new session id as false, and never
        lowers one it was told is true."""
        with self._lock:
            found = self.thread_id
            thread_id = found or self.resume
            turned = self._own_turned
        if found:
            self.claims.note_session(found)
        report: dict = {}
        if thread_id:
            report["session_id"] = thread_id
            if turned is not None:
                report["turned"] = turned
            if register:
                report["new_session"] = False
        elif register:
            report["new_session"] = True
        source = self.cache_source()
        if source:
            report["cache_source"] = source
        takes = self.takes_steer()
        if takes is not None:
            report["takes_steer"] = takes
        return report

    # ------------------------------------------------------------------ the launch
    def _make_holder(self) -> None:
        """The base's holder, with the wrapper's claim socket in the session's runtime
        directory and the host process as the claim's root: the adapter is forked away
        from the host, so its own process tree holds no part of the session."""
        super()._make_holder()
        from ..membership import TREE, root_of

        if self._claim_socket is not None:
            self.claims.socket_path = Path(self._claim_socket)
        if self.harness_pid is not None:
            root = root_of(self.harness_pid, TREE)
            self.claims.roots = [root] if root is not None else []
        if self.exit_rule is not None:
            self._launch_claim.update(headless=True, exit=list(self.exit_rule.values))
            self.claims.claim = dict(self._launch_claim)
            self.claims.on_end = lambda: self.end_headless(headless_mod.EXIT_SESSION)

    def _directors(self) -> tuple:
        """The agent's launch-declared directors, the ones layer one's director sentence
        keys on: its policy directors left out."""
        from ..directors import launch_declared

        return launch_declared(getattr(self.agent, "directors", None) or (),
                               getattr(self.agent, "policy_directors", None) or ())

    def find_session(self):
        """turns' session of the host, once it is ready. Looks in steps of `find_step`
        while the host runs and the adapter has not been stopped; raises `HostGone`
        when the host ended first. A session whose harness is not `HARNESS` is closed and
        never taken."""
        while True:
            if self._stop.is_set():
                raise HostGone("the adapter was stopped before the session was ready")
            if not self._alive():
                if self.resume is not None:
                    # The daemon has held T for this name since the register: the
                    # launch's log says the resume failed.
                    self.log.warning("the hosted session of %s ended before it resumed thread "
                                     "%s", self.agent.qualified, self.resume)
                raise HostGone("the hosted session ended before its session was ready")
            if self.launched is not None and self.host_pid is None:
                self.host_pid = self._host_by_launcher()
                if self.host_pid is None:
                    self._stop.wait(min(self.find_step, 1.0))
                    continue
                self.log.info("the hosted session of %s is pid %d, under its launcher %d",
                              self.agent.qualified, self.host_pid, self.launched())
            try:
                session = self._find(self.host_pid, self.find_step)
            except TimeoutError:
                continue
            if session.harness == self.HARNESS:
                return session
            session.close()
            if not self._other_harness_said:
                self._other_harness_said = True
                self.log.warning("the session at pid %s is a %r session, not this adapter's "
                                 "%r; its mail waits", self.host_pid, session.harness,
                                 self.HARNESS)
            self._stop.wait(self.find_step)

    def _host_by_launcher(self) -> int | None:
        """The host's pid under its launcher, once the wrapper names that launcher."""
        launched = self.launched()
        if launched is None or self._find_launched is None:
            return None
        return self._find_launched(launched)

    def start_port(self) -> None:
        """Say bound, find the host's session, become its stop handler and watch it. A
        failure here ends the launch: there is no session to deliver into."""
        if self._on_bound is not None:
            self._on_bound()
        if self.exit_rule is not None:
            self._start_headless()
        session = self.find_session()
        thread_id = session.session_id
        born_with = self._born_with_record()
        self._born_with = born_with
        if thread_id:
            self._record_write(thread_id, born_with)
        with self._lock:
            self.session = session
            self.thread_id = thread_id
        # The first registration's reload, now that there is a session to ask.
        self._start_reload()
        # The stop handler is a capability: a session that doesn't offer it takes mail
        # at its turn boundaries only.
        if "stop-handler" in session.capabilities:
            self._stops = session.handle_stops(self.on_stop)
        # The facts are read at the subscription: no turn event falls between them and
        # the first event the watch gives.
        watch = self._watch_handle = session.watch()
        facts = watch.facts
        raised = getattr(facts, "ready", None)
        with self._lock:
            self.turn_open = bool(facts.turn_open)
            # The watch replays nothing: turns' ready for the first load reaches it only
            # when no ready had been raised at the subscription. One that had been says
            # whether the resumed thread has had a turn.
            self._first_resume_unseen = self.resume is not None and raised is None
            if raised is not None:
                self._learn_turned(getattr(raised, "source", None))
            # A turn that ended before the subscription (a quick first turn can)
            # reaches no event: the facts' count says the thread has turned, whatever a
            # ready said, and the ready report below carries it.
            if facts.turn_number - (1 if facts.turn_open else 0) > 0:
                self._own_turned = True
        self._watcher = threading.Thread(target=self._watch, args=(watch,),
                                         daemon=True, name="comms-hosted-watch")
        self._watcher.start()
        self.log.info("found hosted session %s for %s through turns", thread_id,
                      self.agent.qualified)
        if self.exit_watch is not None:
            # The brief is the session's first turn, before any mail: its hand is open
            # before the ready below can release a row.
            self._deliver_brief(session)
        if self.resume is not None:
            # The first load resumed the thread: one resume ready, from here.
            self.owed_session_changed(SOURCE_RESUME, thread_id)
            self.report_ready(SOURCE_RESUME)
        else:
            # The launch is the session start; a fresh session's mail goes as it comes up.
            self.report_ready(SOURCE_STARTUP)
        self._wake.set()

    # ------------------------------------------------------------------ headless
    def _deliver_brief(self, session) -> None:
        """Hand the brief to the session as its first turn, `ref="brief"`. Its hand is a
        boundary, so no mail goes while it is open; a refusal or loss fails the brief."""
        with self._lock:
            self.exit_watch.offers_shells = "agents" in session.capabilities
            self.exit_watch.on_found()
            hand = Hand(headless_mod.BRIEF_REF, None, (), self.brief or "", steer=False)
            self.hands[hand.ref] = hand
        try:
            delivery = session.deliver(hand.text, ref=hand.ref)
        except Exception as exc:                              # noqa: BLE001
            self.log.warning("the hand-in of the brief failed: %s", exc)
            delivery = _Unsent(HandInFailed(f"the hand-in failed: {type(exc).__name__}: "
                                            f"{exc}"), hand.ref)
        hand.delivery = delivery
        self.log.info("handed the brief to turns as delivery %s", delivery.id)
        threading.Thread(target=self._wait, args=(hand,), daemon=True,
                         name="comms-hosted-wait").start()
        self._headless_wake.set()

    def _headless_who(self) -> str:
        return self.agent.qualified

    def _headless_identity(self) -> str | None:
        with self._lock:
            return self.identity

    def _headless_look(self) -> bool:
        identity = self._headless_identity()
        return bool(identity) and bool(self.notify_activity(identity, "look"))

    def _headless_daemon(self):
        return self._daemon

    def _headless_session(self):
        return self.session

    def stop_before_unbind(self) -> None:
        # The exit watch's thread waits on this between ticks: it sees the stop now.
        self._headless_wake.set()
        stops, self._stops = self._stops, None
        watch, self._watch_handle = self._watch_handle, None
        for thing in (stops, watch):
            if thing is not None:
                try:
                    thing.close()
                except Exception:                           # noqa: BLE001
                    self.log.debug("closing %r failed", thing, exc_info=True)
        with self._lock:
            reloader = self._reloader
        if reloader is not None:
            reloader.join(RELOAD_JOIN)

    # ------------------------------------------------------------------ comms' tools
    def tool_token_registered(self, *, served: bool) -> None:
        """A registration the daemon answered: when it serves the tools, the host's
        server list is reloaded, now or once the session is found."""
        if not served:
            return
        with self._lock:
            self._reload_owed = True
        self._start_reload()

    def _start_reload(self) -> None:
        """Start the reload thread when a reload is owed, the session is known, and none
        runs (the one that runs sends an owed one when it is done)."""
        with self._lock:
            if (not self._reload_owed or self.session is None or self._stop.is_set()
                    or self._reloader is not None):
                return
            t = self._reloader = threading.Thread(target=self._reload_loop, daemon=True,
                                                  name="comms-hosted-reload")
        t.start()

    def _reload_loop(self) -> None:
        try:
            while True:
                with self._lock:
                    session = self.session
                    if not self._reload_owed or session is None or self._stop.is_set():
                        self._reloader = None
                        return
                    self._reload_owed = False
                self._reload(session)
        except BaseException:
            with self._lock:
                self._reloader = None
            raise

    def _reload(self, session) -> None:
        """One `mcp.reload` of the host's servers, when the host offers it. A failure is
        logged: the host settles its servers again at its next ready."""
        try:
            if MCP_TOKEN_CAPABILITY not in session.capabilities:
                self.log.info("the hosted session of %s offers no mcp.reload; its servers are "
                              "not reloaded", self.agent.qualified)
                return
            answer = session.mcp_reload(timeout_s=RELOAD_WAIT)
        except Exception as exc:                              # noqa: BLE001
            self.log.warning("mcp.reload for %s failed: %s", self.agent.qualified, exc)
            return
        self.reloads.append(answer)
        self.log.info("mcp.reload for %s: reloaded %s, servers %s", self.agent.qualified,
                      answer.get("reloaded"), answer.get("servers"))

    # ------------------------------------------------------------------ the session's events
    def _watch(self, watch) -> None:
        try:
            for event in watch:
                if self._stop.is_set():
                    return
                try:
                    if self._on_event(event):
                        return
                except Exception:                           # noqa: BLE001
                    self.log.exception("a session event of %s failed", self.agent.qualified)
        finally:
            if not self._stop.is_set() and not self.gone.is_set():
                self._on_gone("the session's event stream ended")

    def _on_event(self, event) -> bool:
        """One event of `watch()`. True once the session is gone."""
        self._adopt_thread(getattr(event, "session_id", None))
        kind = type(event).__name__
        if kind == "TurnStarted":
            self._turn_started(event.turn_id, [r.ref for r in event.deliveries])
        elif kind == "TurnSteered":
            self._turn_steered(event.turn_id, event.delivery.ref)
        elif kind == "TurnEnded":
            self._turn_ended(event.turn_id, event.outcome,
                             [r.ref for r in event.deliveries],
                             error=getattr(event, "error", None),
                             synthetic=getattr(event, "synthetic", False),
                             error_kind=getattr(event, "error_kind", None),
                             resets_at=getattr(event, "resets_at", None))
        elif kind == "Ready":
            self._ready(event.source, event.session_id)
        elif kind == "Gone":
            self._on_gone(event.reason)
            return True
        return False

    def _adopt_thread(self, session_id) -> None:
        """A launch with no window returns once its first load was tried, and a failed
        one leaves turns with no thread yet. The first event that names the thread
        gives it to comms: the thread record, and the daemon's evidence."""
        if not session_id:
            return
        with self._lock:
            if self.thread_id is not None:
                return
            self.thread_id = session_id
        self._record_write(session_id, self._born_with)
        self.log.info("hosted session %s of %s named by turns", session_id,
                      self.agent.qualified)
        self.report_refresh()

    def _adopt_clear(self, session_id) -> None:
        """Adopt the session named by a clear ready and report that cycle."""
        if not session_id:
            return
        with self._lock:
            if self.thread_id == session_id:
                return
            self.thread_id = session_id
            self._own_turned = False
            self.turn_open = False
            self.active_turn_id = None
        self._record_write(session_id, self._born_with)
        self.owed_session_changed(SOURCE_CLEAR, session_id)
        self.report_ready(SOURCE_CLEAR)
        self.log.info("hosted session %s of %s adopted after clear", session_id,
                      self.agent.qualified)

    def _turn_started(self, turn_id, refs=()) -> None:
        """A turn started, whoever started it. While the reply reminder holds a turn
        open, a new turn resolves it, as a prompt does on the shim. The digests it opened
        with are marked started (`activity` with their ids), which is not an ack."""
        with self._lock:
            self.turn_open = True
            self.active_turn_id = turn_id
            resolves = self.blocked and turn_id != self._blocked_turn
            digests = [self.hands[r].digest for r in refs
                       if r in self.hands and self.hands[r].digest is not None]
            if self.exit_watch is not None:
                self.exit_watch.on_turn_started()
        if resolves:
            self.clear_block()
        self._report_started(digests)

    def _turn_steered(self, turn_id, ref) -> None:
        """The running turn took a steered digest: it is marked started."""
        with self._lock:
            hand = self.hands.get(ref)
        if hand is not None and hand.digest is not None:
            self.log.info("turn %s of %s took the steered digest %s", turn_id,
                          self.agent.qualified, hand.digest)
            self._report_started([hand.digest])

    def _report_started(self, digests) -> None:
        """`activity` with no kind, naming the digests a turn took when there are any."""
        with self._lock:
            identity = self.identity
        if identity and not self.offline:
            self.notify_activity(identity, **({"ref": list(digests)} if digests else {}))

    def _turn_ended(self, turn_id, outcome: str, refs, *, error: str | None = None,
                    synthetic: bool = False, error_kind: str | None = None,
                    resets_at: float | None = None) -> None:
        """A turn ended: each digest it names settles, `handled` on `answer` and
        `unhandled` otherwise, in one `turn` frame. Before the frame goes, the end
        arms or ends the limit hold (`_judge_hold`)."""
        ids: list = []
        is_brief = headless_mod.BRIEF_REF in refs
        brief_completed = False
        records_turn = False
        with self._lock:
            self.turn_open = False
            if self.active_turn_id == turn_id:
                self.active_turn_id = None
            for ref in refs:
                hand = self.hands.pop(ref, None) if ref else None
                if hand is not None:
                    ids.extend(hand.ids)
            first = not self._own_turned
            self._own_turned = True
            self._judge_hold(turn_id, outcome, took_mail=bool(ids), error=error,
                             synthetic=synthetic, error_kind=error_kind,
                             resets_at=resets_at)
            if self.exit_watch is not None:
                self.exit_watch.on_turn_ended(
                    outcome, error=error, is_brief=is_brief)
                brief_completed = self.exit_watch.brief_outcome == ANSWER
                records_turn = is_brief or outcome in (ANSWER, "error")
                self._headless_wake.set()
        if records_turn:
            self._record_turn_result(outcome, error,
                                     phase="brief" if is_brief else "later",
                                     brief_completed=brief_completed)
        completed = outcome == ANSWER
        self.report_turn_end(handled=ids if completed else (),
                             unhandled=() if completed else ids)
        self.clear_block()
        self.log.info("turn %s of %s ended %s: %d message(s) %s", turn_id,
                      self.agent.qualified, outcome, len(ids),
                      "handled" if completed else "unhandled")
        if first:
            self.report_refresh()          # `turned` changed: a report refresh

    # ------------------------------------------------------------------ the limit hold
    @property
    def limit_hold(self) -> bool:
        """Whether a limit hold stands (no mail is handed in)."""
        return self._hold.standing

    def _judge_hold(self, turn_id, outcome: str, *, took_mail: bool, error, synthetic,
                    error_kind, resets_at) -> None:
        """A turn's end and the limit hold, under the lock. `answer` ends the hold and
        its episode and clears the count. A turn that took mail and ended `error`
        counts; the second in a row arms the hold, and so, at once, does any end marked
        synthetic. Once armed, however it was, the episode is open until a turn ends
        `answer`, and each further turn that took mail and ended `error` arms it again
        at the next step. `aborted` and `refusal` arm nothing, and a turn that took no
        mail and ended `error` neither counts nor clears the count."""
        if outcome == ANSWER:
            self._failed_turns = 0
            if self._hold.started is not None:
                self.log.info("the limit hold of %s ends: turn %s ended answer",
                              self.agent.qualified, turn_id)
            self._hold.end_episode()
            return
        if outcome in HOLDS_NOTHING:
            return
        if took_mail and outcome == ERROR:
            self._failed_turns += 1
        episode_open = self._hold.started is not None
        if synthetic or (took_mail and outcome == ERROR
                         and (episode_open
                              or self._failed_turns >= FAILED_TURNS_TO_HOLD)):
            self._hold.arm(error_kind=error_kind, error=error, resets_at=resets_at,
                           turn_id=turn_id, tells=took_mail or bool(self.queue),
                           why=limit_hold_mod.NO_REQUEST if synthetic else IN_A_ROW)

    def _hold_stands(self) -> bool:
        """Whether the limit hold keeps this flush from handing anything in, under the
        lock. Its deadline passed with no turn open and nothing handed, it clears (the
        episode stays open) and this flush is its one probe: the queue as one digest,
        or, with nothing queued, a `look`, the release point that hands the waiting
        rows."""
        if not self._hold.standing:
            return False
        if self.turn_open or not self._hold.passed() or self.hands or self.blocked:
            if self.queue:
                self._hold.notify()
            return True
        if not self.can_inject():
            return True
        self._hold.clear()
        self.log.info("the limit hold of %s passed its deadline: one digest goes in",
                      self.agent.qualified)
        if not self.queue:
            identity = self.identity
            if identity and not self.offline:
                self.notify_activity(identity, "look")
            return True
        return False

    def _learn_turned(self, source) -> bool:
        """A ready of a resumed thread whose `turned` is not known yet sets it: `startup`
        is turns' ready for a thread with no turn yet, any other source one that has had
        turns. True when `turned` became true, which the daemon must hear. Called under
        the lock."""
        if self._own_turned is not None or not source:
            return False
        self._own_turned = source != SOURCE_STARTUP
        return self._own_turned

    def _ready(self, source, session_id) -> None:
        """A resume or a compaction of the thread. The startup was reported at launch,
        and so was the first load of a thread the launch was told to resume: turns'
        ready for that load, when the watch gives it, is dropped, and every later resume
        (a reconnect's) is reported. turns says `startup`, not `resume`, for that first
        load when the thread has had no turn yet; it is the same load's ready, and is
        dropped the same way. Any later `startup` ready is a reload of a thread that
        still has had no turn, and is not reported: the launch reported the thread's
        start or resume already."""
        with self._lock:
            first = (source in (SOURCE_STARTUP, SOURCE_RESUME) and self._first_resume_unseen
                     and session_id in (None, self.resume))
            if first:
                self._first_resume_unseen = False
            turned = self._learn_turned(source)
        if turned:
            self.report_refresh()          # `turned` changed: a report refresh
        if first:
            self.log.info("the first load's %s ready of thread %s was reported at the "
                          "launch", source, self.resume)
            return
        if source == SOURCE_RESUME:
            self.owed_session_changed(SOURCE_RESUME, session_id)
            self.report_ready(SOURCE_RESUME)
        elif source == SOURCE_COMPACT:
            self.report_ready(SOURCE_COMPACT)
        elif source == SOURCE_CLEAR:
            self._adopt_clear(session_id)

    def _on_gone(self, reason) -> None:
        """The session ended (the window closed, or the host failed): every digest still
        open is `unhandled`, and the launch ends."""
        with self._lock:
            if self.gone.is_set():
                return
            self.gone_reason = str(reason)
            self.gone.set()
            ids = [mid for hand in self.hands.values() for mid in hand.ids]
            self.hands.clear()
            self.turn_open = False
        if ids:
            self.report_turn_end(unhandled=ids, hand_in_failed=True)
        self.log.info("the hosted session of %s ended: %s", self.agent.qualified, reason)
        if not self._stop.is_set():
            self.exit_hook()

    # ------------------------------------------------------------------ the holder
    def on_stop(self, facts) -> str | None:
        """turns' Stop ask: the reply check. The reminder text holds the turn open."""
        tasks = getattr(facts, "task_types", None)
        fields = {"stop_hook_active": getattr(facts, "stop_hook_active", None),
                  "task_types": list(tasks) if tasks is not None else None,
                  "crons": getattr(facts, "crons", None)}
        decision = self.reply_check(fields)
        if not decision.block:
            return None
        # One step under the lock: a turn start read between the mark and the turn's id
        # would find a block with no turn and resolve it.
        with self._lock:
            self._blocked_turn = getattr(facts, "turn_id", None)
            self.mark_blocked(decision.names)
        return decision.block

    def clear_block(self) -> None:
        super().clear_block()
        with self._lock:
            self._blocked_turn = None

    # ------------------------------------------------------------------ delivery
    def can_inject(self) -> bool:
        return self.session is not None and not self.gone.is_set()

    def may_take_held(self) -> bool:
        """A payload released from the queue goes only while no turn runs; at the
        running turn's end the flush starts a new turn with it."""
        return not self.turn_open

    def mirror_session(self) -> str | None:
        with self._lock:
            return self.thread_id

    def _can_steer(self) -> bool:
        return self.takes_steer() is True

    def takes_steer(self) -> bool | None:
        """Whether the found session takes a message mid-turn (`steer` among its
        capabilities), as the session report tells the daemon; None before the session
        is found, or where its capabilities can't be read."""
        session = self.session
        if session is None:
            return None
        try:
            return "steer" in session.capabilities
        except Exception:                                   # noqa: BLE001
            return None

    def flush(self) -> str | None:
        """Plain mail goes only at a boundary: no turn runs and no plain digest waits
        for its turn. While a turn runs, mail sent to steer goes into it by `steer` when the
        session offers it (`flush_interrupt`); the rest waits for the turn's end. A steer
        holds, as the base's flush does, while catch-up is arriving or the adapter is
        offline (a new binding's client is not installed yet). Nothing goes while a
        headless launch's brief is open: mail waits for the brief's turn to end."""
        with self._lock:
            if headless_mod.BRIEF_REF in self.hands or self._hold_stands():
                return None
            if self.turn_open:
                steer = (not self.replaying and not self.offline and self.can_inject()
                         and self._can_steer()
                         and any(self._steerable(p) for p in self.queue))
                if not steer:
                    return None
            elif any(hand.boundary for hand in self.hands.values()):
                return None
            else:
                steer = False
        if steer:
            return self.flush_interrupt()
        return super().flush()

    @staticmethod
    def _steerable(payload) -> bool:
        """Mail sent to steer, for a running turn. Held mail never goes into one, and a
        message `flush_interrupt` turned down is no longer mail sent to steer."""
        return bool(payload.get("interrupt")) and not payload.get("held")

    def flush_interrupt(self) -> str | None:
        """One digest of the queued mail sent to steer whose sender may steer this agent
        (`lower_barred_interrupts`), and only that, rendered with `[steered]` on its
        frame lines and handed by `steer`. The rest of the queue waits for the turn's
        end. Returns the digest text, or None when nothing went. An agent with no
        `steered_by` lets every sender in."""
        with self._lock:
            lower_barred_interrupts(self.queue, getattr(self.agent, "steered_by", None),
                                    directors=getattr(self.agent, "directors", None) or (),
                                    policy=self._policy_directors(),
                                    lead=getattr(self.agent, "lead", None))
            batch = sorted((p for p in self.queue if self._steerable(p)),
                           key=lambda p: int(p["message_id"]))
            if not batch:
                return None
            taken = {id(p) for p in batch}
            self.queue = [p for p in self.queue if id(p) not in taken]
            identity = self.identity
            binds = self.in_hand.binds
        batch, rest = first_hand(batch)
        if rest:
            with self._lock:
                if binds == self.in_hand.binds:
                    self.queue = rest + self.queue
        batch = self._open_batch(batch, binds=binds)
        if not batch:
            return None
        ids = tuple(str(p["message_id"]) for p in batch)
        high = max(int(mid) for mid in ids)
        try:
            text = render_digest(batch, None, self.agent.directors, clock=self.clock,
                                 steered=True, policy=self._policy_directors(),
                                 without_start_text=self._without_start_text())
            receipt = self._hand_in(text, high, ids, steer=True,
                                    senders=digest_senders(batch),
                                    report=invocation_of(batch[0]) if batch else None,
                                    report_kind=report_kind_of(batch[0]) if batch else None)
        except BaseException:
            self.release_held(ids)
            raise
        with self._lock:
            self.injected.append(text)
            now = self.clock()
            directors = tuple(getattr(self.agent, "directors", None) or ())
            session_id = self.mirror_session()
            for p in batch:
                self.reply_ledger.open(p, directors, session_id, now,
                                       policy=self._policy_directors())
        self.on_delivered(text, high, identity, len(batch), receipt)
        return text

    def deliver(self, text: str, high: int, identity, count: int, *, report=None,
                report_kind=None):
        """Hand the boundary digest to turns by `deliver`, named by its digest id. The
        receipt is the ref; the digest settles from its turn's end, or from its own
        outcome when no turn will name it. A hand-in whose answer did not come may be in
        a turn already, so it is waited on, never handed again.
        `report` is the invocation id when the digest is one granted send."""
        return self._hand_in(text, high, self.digest_ids(high), steer=False,
                             senders=digest_senders(self.digest_batch(high)),
                             report=report, report_kind=report_kind)

    def _hand_in(self, text: str, high: int, ids, *, steer: bool, senders=(),
                 report: str | None = None, report_kind: str | None = None) -> str:
        """One digest to the session, by `steer` or `deliver`, with `by="comms"` and its
        messages' `senders`, and a thread that waits for its outcome. `report` goes
        along when the session's method accepts it. The hand is recorded before the
        call, so a turn that names it before the call returns still finds it."""
        with self._lock:
            digest = self.digest_of.get(str(high))
            if digest is None:             # a bind since the open cleared the map
                digest = self.hand_name(high)
            ref = str(digest) if digest is not None else f"message-{high}"
            hand = Hand(ref, digest, ids, text, steer=steer, senders=senders,
                        report=report, report_kind=report_kind)
            self.hands[ref] = hand
            session = self.session
        try:
            call = session.steer if steer else session.deliver
            delivery = call(text, **_hand_args(call, ref, senders, report, report_kind))
        except Exception as exc:                              # noqa: BLE001
            self.log.warning("the hand-in of digest %s failed: %s", ref, exc)
            delivery = _Unsent(HandInFailed(f"the hand-in failed: {type(exc).__name__}: "
                                            f"{exc}"), ref)
        hand.delivery = delivery
        self.log.info("handed digest %s to turns by %s as delivery %s", ref,
                      "steer" if steer else "deliver", delivery.id)
        threading.Thread(target=self._wait, args=(hand,), daemon=True,
                         name="comms-hosted-wait").start()
        return ref

    def _live(self, hand: Hand) -> bool:
        return not self._stop.is_set() and self.hands.get(hand.ref) is hand

    def _wait(self, hand: Hand) -> None:
        """Wait for a hand-in's start on its own thread. Taken, the turn's end settles
        it. A steer refused `idle` or `loading` falls back to `deliver`, once. An unknown
        outcome is waited on, never replayed; a timeout keeps the digest open and waits
        again."""
        while True:
            try:
                value = hand.delivery.wait_started(None)
            except TimeoutError:
                if not self._live(hand):
                    return
                self._stop.wait(self.wait_retry)
                continue
            except Exception as exc:                          # noqa: BLE001
                self.log.exception("waiting on digest %s failed", hand.ref)
                value = HandInFailed(f"the wait failed: {type(exc).__name__}: {exc}")
            if (type(value).__name__ == "Refused" and hand.steer and not hand.fell_back
                    and value.reason in STEER_FALLBACK):
                if self._fall_back(hand, value.reason):
                    continue
                return
            break
        self._on_result(hand, value)

    def _fall_back(self, hand: Hand, reason: str) -> bool:
        """A steer refused `idle` or `loading`: `deliver` the same text with the same
        ref, `by`, senders and report, once. False when the hand settled or the session
        ended meanwhile."""
        with self._lock:
            if not self._live(hand) or self.gone.is_set():
                return False
            session = self.session
            hand.fell_back = True
        self.log.info("the steer of digest %s was refused %s; delivering it instead",
                      hand.ref, reason)
        try:
            hand.delivery = session.deliver(
                hand.text, **_hand_args(session.deliver, hand.ref, hand.senders,
                                        hand.report, hand.report_kind))
        except Exception as exc:                              # noqa: BLE001
            hand.delivery = _Unsent(HandInFailed(f"the hand-in failed: "
                                                 f"{type(exc).__name__}: {exc}"), hand.ref)
        return True

    def _on_result(self, hand: Hand, value) -> None:
        """A hand-in's start, or why it has none. Taken (`Started`, or `Ended` for a
        turn already over), the turn's end on the watch settles it. Anything else means
        no turn will name it: it is unhandled at once."""
        kind = type(value).__name__
        if kind in ("Started", "Ended"):
            return
        with self._lock:
            if self.hands.get(hand.ref) is not hand:
                return                     # settled already, by its turn's end
            del self.hands[hand.ref]
        reason = getattr(value, "reason", "")
        if hand.ref == headless_mod.BRIEF_REF and self.exit_watch is not None:
            self.log.warning("the brief for %s %s (%s)", self.agent.qualified,
                             "was refused" if kind == "Refused" else "was lost", reason)
            with self._lock:
                why = f"{kind.casefold()}: {reason}"
                self.exit_watch.on_brief_failed(why)
            self._record_turn_result("error", why, phase="brief", brief_completed=False)
            self._headless_wake.set()
            return
        self.log.warning("digest %s for %s %s (%s): %d message(s) unhandled", hand.ref,
                         self.agent.qualified,
                         "was refused" if kind == "Refused" else "was lost", reason,
                         len(hand.ids))
        self.report_turn_end(unhandled=hand.ids, hand_in_failed=True)

    def on_delivered(self, text: str, high: int, identity, count: int, receipt) -> None:
        if self._daemon is not None:
            self.notify_injected(identity, high, text)
        self.log.info("injected %d message(s) for %s through %s as digest %s",
                      count, identity, high, receipt)

    def retry_delay(self) -> float:
        return FLUSH_RETRY




__all__ = ["ANSWER", "FIND_STEP", "FLUSH_RETRY", "Hand", "HandInFailed", "HostGone",
           "HostedAdapter", "MCP_TOKEN_CAPABILITY", "RELOAD_JOIN", "RELOAD_WAIT",
           "SOURCE_CLEAR", "STEER_FALLBACK", "WAIT_RETRY", "_turns_find"]
