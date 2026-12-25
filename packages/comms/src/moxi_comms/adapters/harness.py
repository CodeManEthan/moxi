"""The skeleton every daemon-socket adapter shares, and the hooks its port fills in.

An adapter binds one name on the daemon socket, puts that name's mail in front of a
model at a turn boundary, and reports each turn's end to the daemon, which keeps the
books: the rows, the digests and the cursor. Most of that is the same in
every adapter: the daemon binding and its liveness, the queue and the replay hold, the
one flush path, supervision and the daemon notifications. That is this class. What is a
harness's own -- how a digest gets into its session, which outcomes put a batch back,
and how the harness says a turn finished -- is the port, a subclass that fills in the
hooks below. `adapters/codex` and `adapters/opencode_hosted` are the ports today.

The class runs in exactly the order the adapters ran before it existed, and each place
where they differed is a flag or a hook here, so moving onto it changed no behavior.

**When a batch goes back.** The flush path puts a batch back on the queue only when the
port's `deliver` returns `REQUEUE`, and a port returns it only for an outcome after which
an immediate retry cannot put the same digest into a live turn it already reached. Any
other value is a receipt, and a receipt is a delivery: the digest is recorded and the
receipt is handed to `on_delivered`. The base tests `receipt is REQUEUE` and never the
receipt's truth, so a receipt of None is a delivery. Whether that digest is ever acked
is the port's call, on its harness's own evidence that the turn completed.

**The books.** Before it renders a batch, the flush opens a digest with the daemon
(`open_digest`), and renders only the ids the answer keeps. The port reports a turn's end
in message ids (`report_turn_end`); the base sends `turn_ended` with the digests that hold
them. The adapter writes no comms state of its own: a digest whose turn can't be
identified is reported unhandled and replays.

**In hand across a bind.** A message put in the session belongs to this launch, not to
its connection (`binding.InHand`, kept in memory). A daemon restart or a dropped
connection puts its row back to waiting, and the new binding hands it again; the adapter
keeps that hand-over as a copy and does not queue it. Before each flush, `reopen` takes
each copy into a digest of the new binding: one still in its turn is acked at that turn's
end, one whose turn ended with an answer is acked at once (`hand_in_failed`, which
settles only), and one whose turn failed goes in as new mail. Whatever it can't tell was
read goes in again: a repeat is right and a loss is wrong. A `turn_ended` the daemon
refused or didn't answer while the connection stayed is sent again by the same step,
with its own marks, after `FLUSH_RETRY`.
"""

from __future__ import annotations

import itertools
import logging
import os
import signal
import sys
import threading
import time

from .. import claimfile
from .. import owed as owed_mod
from ..claimhold import CLAIM_SOCKET_ENV, ClaimHolder
from ..client import (DaemonClient, DaemonError, DaemonOffline, DaemonTimeout,
                      LauncherRequest, backoff_delays, own_work_dir)
from ..config import ConfigError
from ..context import BARE_COMMS
from ..membership import DEFAULT_PROC, TREE, Root
from . import binding
from .claude_shim import (ACTIVITY_METHODS, OFFLINE_MESSAGE, first_hand,
                          invocation_of, render_digest, report_kind_of,
                          survive_supervisor_error, takes_report_kind)

#: The one value of `deliver` that puts a batch back on the queue.
REQUEUE = object()

#: How long a port that doesn't answer `retry_delay` waits after a `REQUEUE`, and how long
#: `reopen` waits after a refused or unanswered try.
FLUSH_RETRY = 1.0
#: How long `reregister` waits for the daemon to drop the registration it replaces.
REREGISTER_WAIT = 5.0


class DroppedAfterAnswer(DaemonOffline):
    """The daemon answered a register and the connection closed before the adapter took
    the binding: nothing is bound, and the supervisor registers again."""


#: The one turn status that acks a digest, in what a port hands `TurnLedger.completed`.
TURN_COMPLETED = "completed"

#: The `kind` of an `activity` frame: `ready` at a session start, clear,
#: compaction or resume, always with its `source`. A turn end of the agent is the
#: `turn_ended` request. A report refresh is `activity` with no kind.
ACTIVITY_READY, ACTIVITY_TURN = "ready", "turn"
SOURCE_STARTUP, SOURCE_RESUME, SOURCE_CLEAR, SOURCE_COMPACT = (
    "startup", "resume", "clear", "compact")


def launch_stamp() -> str:
    """`<pid>@<UTC start>`: which wrapper process wrote a thread record or session
    file. A launch is one wrapper process, so this names the launch."""
    from datetime import datetime, timezone

    started = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    return f"{os.getpid()}@{started}"  # noqa: MX7 -- a process id


def plan_head(agent, roster, say, *, record: str) -> None:
    """The head of a wrapper's plan: the identity, roster, cwd, `record` (the
    harness's own line for the thread or session it keeps), and the agent's directors
    when it has any, each policy director marked (`session.directors_line`), or that it
    opted out of them."""
    from .session import directors_line

    say(f"identity   {agent.qualified}")
    say(f"  roster     {roster.source}")
    say(f"  cwd        {agent.cwd}")
    say(record)
    said = directors_line(agent.directors, getattr(agent, "policy_directors", ()),
                          opted_out=not getattr(agent, "takes_policy_directors", True))
    if said:
        say(f"  directors  {said}")


def plan_comms(comms_path, say) -> None:
    """The plan's line for the comms an agent's shell runs: the resolved `moxi` script,
    or the bare command when this environment has none."""
    say(f"  comms      {comms_path or BARE_COMMS + ' (this environment has no moxi script)'}")


class TurnLedger:
    """Pending injections, keyed `turnId -> every message id of the digests in it`.

    `claude-shim`'s single `awaiting_completion` string does not generalise: steering N
    digests into one live turn yields ONE completion covering all of them, and a resumed
    connection also sees completions for turns this adapter never injected into.

    A port keys it by whatever id its CLI gives the turn or the prompt the digest went
    into, and hands `completed` (or `end`) a dict with that `id` and a `status`, which is
    `TURN_COMPLETED` only when the CLI's own evidence says the turn finished. Each turn
    keeps the ids of every digest steered or started into it, not only the highest, so
    when the turn ends the adapter knows exactly which ids it held for it.
    """

    def __init__(self):
        self._pending: dict[str, list[str]] = {}

    def on_injected(self, turn_id: str | None, message_id, ids=()) -> None:
        """Record a digest injected into `turn_id`: its highest message id and every id
        it carried (`ids`)."""
        if not turn_id:
            # An injection whose turn id could not be established is deliberately not
            # tracked: an untracked digest is never acked, so it replays.
            return
        kept = self._pending.setdefault(turn_id, [])
        for mid in (*ids, message_id):
            if str(mid) not in kept:
                kept.append(str(mid))

    def pending(self, turn_id: str) -> str | None:
        """The highest message id injected into `turn_id`, or None."""
        kept = self._pending.get(turn_id)
        return max(kept, key=int) if kept else None

    def ids(self, turn_id: str) -> tuple:
        """Every message id injected into `turn_id`, in the order they went in."""
        return tuple(self._pending.get(turn_id, ()))

    @property
    def turns(self) -> tuple:
        return tuple(self._pending)

    def tracks(self, turn_id: str | None) -> bool:
        return turn_id in self._pending

    def end(self, turn: dict) -> tuple:
        """A turn ended: (the message id to advance to or None, every id it carried).

        The id to advance to is None for all three of: a turn nobody injected into (the
        operator's TUI turn, whose ids are empty too), an `interrupted` turn, and a
        `failed` turn. The last two take the safe direction -- no advance, and the
        digest replays on the next registration."""
        turn_id = turn.get("id")
        if turn_id not in self._pending:
            return None, ()
        kept = tuple(self._pending.pop(turn_id))
        through = max(kept, key=int) if turn.get("status") == TURN_COMPLETED else None
        return through, kept

    def completed(self, turn: dict) -> str | None:
        """A `turn/completed` arrived. Returns the message id to advance to, or None
        (`end`'s first half)."""
        return self.end(turn)[0]


#: Which harness adapter this is in its process: the first is keyed by its pid and
#: start time alone, as a wrapper always is; a test that builds several gets suffixes.
_HOLDERS = itertools.count()


class HarnessAdapter:
    """One identity's daemon binding, queue, flush path and supervision."""

    # ---------------------------------------------------------------- set by the port
    #: The daemon kind this adapter registers as.
    KIND: str = ""
    #: What the port keys by the qualified name, for the bind error.
    STATE_NOUN: str = "state file"
    #: One delivery in flight per identity: mail that arrives during one queues, and the
    #: next flush coalesces it.
    ONE_AT_A_TIME: bool = False
    #: Say nothing when the daemon connection closes because `stop()` closed it.
    QUIET_OFFLINE_ON_STOP: bool = False
    #: The port reports each digest's turn end itself (`release_held` with the ids its
    #: `TurnLedger` kept), so a delivered digest's ids stay held until then. A port that
    #: reports none has finished the digest's turn when `deliver` returns.
    HOLDS_UNTIL_TURN_ENDS: bool = False
    #: A launch into a name another session holds waits for it. A wrapper that refuses
    #: such a launch before its harness starts turns this off.
    WAIT_WHEN_HELD: bool = True
    #: The port's own logger.
    log: logging.Logger = logging.getLogger("comms.harness")
    #: The session's token for comms' tools (`binding.ToolToken`), registered after
    #: every bind; None when the launch carries none.
    tool_token: binding.ToolToken | None = None
    #: The form of layer one this session was taught (`context.layer_one_form` of its
    #: launch), read before the token leaves the environment; None is the CLI form. The
    #: reply reminder follows it.
    layer_form: str | None = None

    def __init__(self, agent, *, socket_path=None, autoreconnect: bool = True,
                 backoff=None, status_sink=None, clock=time.time, exit_hook=None):
        # Reads `agent.directors` and `agent.policy_directors` (at render) and nothing
        # else of the agent here.
        self.agent = agent
        self.clock = clock                 # only the catch-up header reads it
        self.socket_path = socket_path     # the DAEMON socket
        self.autoreconnect = autoreconnect
        self.status_sink = status_sink or (lambda text: self.log.warning("%s", text))
        self._backoff = backoff

        # identity / daemon
        self.identity: str | None = None
        self.tier: str | None = None
        self.offline = True
        self.replaying = False
        self.replay_notice: str | None = None
        self.queue: list = []
        #: Ids queued or injected under this binding whose digest's turn has not ended:
        #: a second hand-over of one is dropped. A new binding starts it empty, since
        #: the daemon hands the name's rows again at every bind.
        self.held_ids: set[str] = set()
        #: The digest the daemon opened for each message id injected under this
        #: binding, until its turn's end is reported (`open_digest`, `turn_ended`).
        self.digest_of: dict[str, int] = {}
        #: The digest of each batch by its high id, from its open until `on_injected`
        #: names it (a port may report the turn's end before it reports the injection).
        self._opened: dict[str, int] = {}
        #: The ids of each digest the flush is handing the port, by its high id
        #: (`digest_ids`), while `deliver` runs.
        self._digests: dict[str, tuple] = {}
        #: The payloads of the same digest, by its high id, while `deliver` runs
        #: (`digest_batch`): a port that may have to put a digest back in the queue
        #: later (OpenCode's follow of a window /new) keeps them.
        self._batches: dict[str, list] = {}
        #: Ids whose digest's turn ended without completing, or went into a turn the
        #: port could not identify, and whose digests the next `turn_ended` names
        #: `unhandled`.
        self.unhandled_owed: list[str] = []
        #: The `turn_ended` reports of this binding the daemon refused or didn't answer,
        #: each with its own marks, the last refused last: `reopen` sends them again.
        self._owed_reports: list[dict] = []
        #: A `ready` whose moment came while the adapter was not bound: its `source`,
        #: sent once right after the next register's answer.
        self._owed_ready: str | None = None
        self.injected: list = []           # digest texts, for the tests and the smoke

        self._daemon: DaemonClient | None = None
        #: The launch this session belongs to, which each bind names.
        self.launcher_request = LauncherRequest()
        self._lock = threading.RLock()
        #: What this launch has in hand, kept across binds (`binding.InHand`).
        self.in_hand = binding.InHand(self._lock)
        self._wake = threading.Event()
        self._stop = threading.Event()
        #: The exception type the supervisor last reported, so it says each once.
        self._supervisor_error: str | None = None
        self._running = False              # the ONE_AT_A_TIME mark
        self._threads: list = []
        #: The start attempts' record reads (`read_for_register`, `read_for_attempt`).
        self._attempt_no = 0
        self._attempt: tuple | None = None        # (attempt number, read)
        self._registered: tuple | None = None     # the read the last register reported
        self._pinned_read: tuple | None = None    # what a re-register must report
        #: The hold each injection was made under, by the high message id it carried: a
        #: batch put back after the name was released is dropped, not requeued.
        self.marks: dict = {}
        #: Reply enforcement, as the Claude shim keeps it: the ledger of owed replies,
        #: opened when `deliver` returns a receipt (the model has the digest); this
        #: adapter's own reminders in the running turn (0 or 1); whether a reminder
        #: holds the turn now. `owed_query(identity, authors, referents)` is the
        #: daemon's `owed` query on a short connection of its own; a test may answer it.
        self.owed_query = self._query_owed
        self.replies = owed_mod.ReplyCheck(
            self._lock, clock=lambda: self.clock(), identity=lambda: self.identity,
            queued=lambda: bool(self.queue),
            owed_query=lambda *args: self.owed_query(*args),
            connection=lambda: self._daemon,
            stop_facts=lambda fields: self.stop_facts(fields), log=self.log,
            moment="turn end", check="reply check", start="",
            form=lambda: self.layer_form)
        #: Set when the session ends on the harness's side (`exit_hook`'s default): the
        #: wrapper waits on it and stops, running every `finally`. A signal to its own
        #: process would be TerminateProcess on Windows, which runs none.
        self.exit_requested = threading.Event()
        self.exit_hook = exit_hook or self.exit_requested.set
        self._make_holder()
        # The claim socket's `mail` answers the replies this session owes from the
        # ledger; the holder keeps the last refusal itself.
        self.claims.owed_reader = lambda: self.reply_ledger.owed_rows(self.clock())

    def _policy_directors(self) -> tuple:
        """The part of `agent.directors` only the box's `[policy] directors` gave, read at
        render as `agent.directors` is."""
        return tuple(getattr(self.agent, "policy_directors", None) or ())

    # ------------------------------------------------------------------ the claim
    def _make_holder(self) -> None:
        """This adapter is its session's top process and its claim holder. Its claim
        file is keyed by its pid and that pid's start time, so a reused pid never meets
        a dead adapter's file as its own; its claim socket is
        `paths.claim_socket("<pid>-<start>")`, stamped into everything it spawns."""
        from ..paths import claim_socket
        me = os.getpid()
        start = DEFAULT_PROC.start_time(me) or "0"
        n = next(_HOLDERS)
        suffix = "" if n == 0 else f"-{n}"
        self.claims = ClaimHolder(
            kind=self.KIND, key=f"{me}-{start}{suffix}",
            socket_path=claim_socket(f"{me}-{start}{suffix}"),
            lock=self._lock, roots=[Root(me, start, TREE)], keying="pid")
        agent = self.agent
        name, scope = getattr(agent, "name", None), getattr(agent, "scope", None)
        claim = {"name": name, "scope": scope, "global": scope == "global",
                 "qualified": getattr(agent, "qualified", None),
                 "tier": None,
                 "directors": list(getattr(agent, "directors", []) or []),
                 "policy_directors": list(getattr(agent, "policy_directors", []) or [])}
        self._launch_claim = claim
        # Held in memory from construction; the file is written at `start`.
        self.claims.claim = dict(claim)
        self.claims.hold = 1

    def claim_env(self) -> dict:
        """What every process this adapter spawns carries: its claim socket."""
        return {CLAIM_SOCKET_ENV: str(self.claims.socket_path)}

    def _claim_start(self) -> None:
        claimfile.sweep_dead_harness_files(self.claims.proc)
        self.claims.start_launch(self._launch_claim)
        self.claims.listen()

    # ------------------------------------------------------------------ lifecycle
    def start(self):
        """Bind, bring the port up, then serve. A launch into a name another session
        holds waits for it (and cannot send while it waits); any other refusal is fatal:
        the identity is not ours to hold."""
        self._claim_start()
        try:
            with self.claims.register_lock:
                self.connect_daemon()
        except DaemonError as exc:
            holder = (exc.data.get("holder") or {}).get("qualified")
            if not (self.autoreconnect and self.WAIT_WHEN_HELD and exc.refused
                    and holder == self.agent.qualified):
                raise
            self.claims.name_refused(holder)
            self.status_sink(f"comms unbound: {self.agent.qualified} is held by another "
                             "session; this one waits for it and cannot send meanwhile.")
        except DroppedAfterAnswer:
            # The daemon was up a moment ago and dropped the connection under the first
            # register: the supervisor registers again, as after any later drop. A
            # daemon that never answered is still the launch's failure, as before.
            if not self.autoreconnect:
                raise
            self.status_sink(OFFLINE_MESSAGE)
        self.start_port()
        self._spawn_thread(self._flush_loop)
        if self.autoreconnect:
            self._spawn_thread(self._supervise)
        return self

    def _spawn_thread(self, target) -> None:
        t = threading.Thread(target=target, daemon=True)
        t.start()
        self._threads.append(t)

    def work_dir(self) -> str | None:
        """The folder the agent works in (the roster's `cwd`, which the harness is
        started in), absolute, for `register`."""
        cwd = getattr(self.agent, "cwd", None)
        return os.path.abspath(str(cwd)) if cwd else own_work_dir()

    def connect_daemon(self) -> None:
        """Register the roster identity. The connection is the liveness anchor."""
        def register(client):
            with self._lock:
                # A new binding, before its first hand-over can land: the last one's
                # rows went back to waiting when it ended, and its digests with it. The
                # daemon hands the rows again, so what this adapter queued under it goes,
                # and so do its digests and the reports it owed them. What the launch
                # has in hand stays: the rows handed again for it are its copies.
                self.queue = []
                self.held_ids = set()
                self.digest_of = {}
                self._opened = {}
                self.unhandled_owed = []
                self._owed_reports = []
                self.in_hand.bind()
            return client.bind(name=self.agent.name, scope=self.agent.scope,
                               global_=self.agent.scope == "global",
                               project=self.agent.scope, adapter=self.KIND,
                               report=self.session_report(register=True),
                               claim=self.claims.key, work_dir=self.work_dir(),
                               launch=self.launcher_request.value())

        def accept(resp):
            qualified = resp["identity"]["qualified"]
            if qualified != self.agent.qualified:
                raise ConfigError(
                    f"the daemon bound this registration as {qualified!r} but the roster "
                    f"calls it {self.agent.qualified!r}. The {self.STATE_NOUN} and the "
                    "daemon's books are both keyed by the qualified name, so a mismatch "
                    "would split the agent in two -- fix the roster key or its scope.")

        def install(client, resp):
            self._daemon = client

        # `replaying` stays armed after a failed or declined register: the flush holds
        # until a register is answered and its replay completes.
        resp = binding.register_and_install(
            self, client_type=DaemonClient, on_close=self._on_daemon_close,
            register=register, accept=accept, install=install, ledger=self.reply_ledger,
            disarm=False, token=self.tool_token, registered=self.tool_token_registered)
        if resp == binding.STOPPED:
            raise DroppedAfterAnswer("comms offline: the adapter stopped while the "
                                     "daemon answered register")
        if resp == binding.DROPPED:
            raise DroppedAfterAnswer(
                "comms offline: the daemon closed the connection after answering "
                "register")
        self.log.info("registered as %s (tier %s, adapter %s%s)",
                      self.identity, self.tier, self.KIND,
                      self.registered_detail())
        with self._lock:
            owed, self._owed_ready = self._owed_ready, None
        if owed:
            self.report_ready(owed)

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        self.stop_before_unbind()
        # The claim file goes before the daemon connection closes. This adapter is its
        # claim's root and still alive at its own release, so only the file being gone
        # tells the daemon the session ended: the release that the close starts then
        # revokes the session's tool token. A daemon that is down here finds the file
        # gone at its next boot instead.
        self.claims.close()
        with self._lock:                   # after a bind that saw no stop, or none
            daemon = self._daemon
        if daemon is not None:
            daemon.close()                 # closing this IS the deregistration
        self.stop_after_unbind()

    # ------------------------------------------------------------------ daemon side
    def _on_push(self, method: str, params: dict) -> None:
        if method == "deliver":
            payload = params["payload"]
            with self._lock:
                if not self.claims.holds:
                    return     # nothing is injected addressed to a claim not held
                mid = str(payload["message_id"])
                if mid in self.held_ids:
                    return     # queued or injected already: a replay handed it again
                if self.in_hand.on_push(mid, payload):
                    self._wake.set()       # a copy of what the launch has in hand
                    return
                self.held_ids.add(mid)
                self.queue.append(payload)
            self._wake.set()
        elif method == "replay_complete":
            with self._lock:
                self.replaying = False
                if params.get("truncated"):
                    self.replay_notice = params.get("notice")
            self.log.info("replay complete for %s at cursor %s", params.get("identity"),
                          params.get("cursor"))
            self._wake.set()

    def _on_daemon_close(self) -> None:
        with self._lock:
            # A connection's reader marks it closed before it runs this, so an installed
            # client that is still connected is not the one closing: this is a replaced
            # connection's close (`reregister`'s, or a declined register's) landing after
            # a newer binding was installed, and that binding stays online. The claim is
            # told under this lock too, as the install tells it `bound`, so a close that
            # comes first cannot mark it offline after the install.
            if self._daemon is not None and self._daemon.connected:
                return
            was_online = not self.offline
            self.offline = True
            released = self.claims.state == claimfile.STANDBY
            if not released:
                self.claims.went_offline()
        if released:
            return                         # standby: the name went elsewhere; nothing to say
        if not was_online:
            return
        if self.QUIET_OFFLINE_ON_STOP and self._stop.is_set():
            return                         # the adapter's own stop closed it
        self.status_sink(OFFLINE_MESSAGE)

    def _supervise(self) -> None:
        """Reconnect to the daemon forever, then give the port its turn.

        Any exception the daemon arm below does not name, and anything the port's turn
        raises, is logged with its traceback, said once per exception type, and the loop
        carries on at its next backoff: no exception ends the thread."""
        delays = self._backoff or backoff_delays()
        while not self._stop.is_set():
            try:
                if self.offline and self.claims.may_register():
                    if not self.claims.register_lock.acquire(blocking=False):
                        self._stop.wait(0.05)
                        continue
                    try:
                        if not self.claims.may_register():
                            continue
                        self.connect_daemon()
                        delays = self._backoff or backoff_delays()
                        self._supervisor_error = None
                        self.status_sink("comms online: reconnected to the delivery "
                                         "daemon.")
                    except DaemonError as exc:
                        holder = (exc.data.get("holder") or {}).get("qualified")
                        if exc.refused and holder == self.agent.qualified:
                            # A name held by another connection: a claim this adapter
                            # has held is gone for good (standby); a launch waits.
                            self.claims.name_refused(holder)
                        self.log.warning("daemon reconnect failed: %s", exc)
                        self._stop.wait(next(delays))
                        continue
                    except (DaemonOffline, ConfigError) as exc:
                        # DaemonError included: a refused or transiently failed
                        # re-register must not escape this thread and end supervision.
                        self.log.warning("daemon reconnect failed: %s", exc)
                        self._stop.wait(next(delays))
                        continue
                    finally:
                        self.claims.register_lock.release()
                if not self.supervise_port():
                    continue                # the port waited out its own backoff
                self._stop.wait(0.05)
            except Exception as exc:                          # noqa: BLE001 -- see docstring
                delays = survive_supervisor_error(self, exc, delays, self.log)

    def open_digest(self, ids) -> dict:
        """`open_digest` for the ids the flush is about to render: the daemon's answer
        (`digest`, the `ids` still deliverable, the `dropped` ones). Raises what the
        client raises."""
        daemon = self._daemon
        if daemon is None or not daemon.connected:
            raise DaemonOffline("comms offline: not connected to the daemon")
        return daemon.call("open_digest", {"ids": [str(mid) for mid in ids]})

    def notify_injected(self, identity, through, digest) -> None:
        """Tell the daemon a digest went in, with its text. `through` is the digest's
        high message id, which names the daemon's digest. When it is below a copy whose
        text-less `injected` went out on this binding, that one goes once more behind
        it: the daemon keeps the last id reported."""
        with self._lock:
            daemon = self._daemon
            opened = self._opened.pop(str(through), None)
            if opened is None:
                opened = self.digest_of.get(str(through))
            if daemon is not None and opened is not None:
                self.in_hand.injected(through)
                behind = self.in_hand.lowered(through)
        if daemon is not None and opened is not None:
            daemon.notify("injected", {"identity": identity, "digest": opened,
                                       "text": digest})
            if behind is not None:
                daemon.notify("injected", {"identity": identity, "digest": behind[1]})

    def notify_activity(self, identity, kind: str | None = None, **fields) -> bool:
        """Tell the daemon the agent did something, with the port's session report.
        With no `kind` it is a report refresh or a turn start and releases nothing;
        `kind` and its fields say what happened (`ready` with `source`). True when the
        frame went out on a connection."""
        daemon = self._daemon
        if daemon is None or not daemon.connected:
            return False
        daemon.notify(ACTIVITY_METHODS.get(kind, "activity"),
                      {"identity": identity, **fields,
                       **self.session_report(register=False)})
        return True

    def reregister(self) -> None:
        """Replace this registration, because what `register` reported is stale: close
        the connection, drop the queue (its rows wait again when the binding ends, and
        the next bind hands them), and register again, so the daemon gates the backlog
        on what is true now. Raises what `connect_daemon` raises once the daemon has had
        `REREGISTER_WAIT` seconds to drop the old one.

        It holds `claims.register_lock` throughout, as `start` does. The old connection's
        close, and a refused bind's, mark the claim offline while this waits for the
        daemon, and the supervisor, which skips a turn while the lock is held, must not
        register in that gap: its bind would refuse this one as already bound, or, refused
        itself by the old binding, put the claim in standby under the binding this makes.
        While the supervisor is between tries of a reconnect it holds the lock through its
        backoff, so a `reregister` then waits for that try to end before it starts."""
        with self.claims.register_lock:
            with self._lock:
                old, self._daemon = self._daemon, None
                self.offline = True              # the close below says nothing
            if old is not None:
                old.close()
            with self._lock:
                self.held_ids.difference_update(str(p["message_id"]) for p in self.queue)
                self.queue = []
                self.replay_notice = None
            deadline = time.monotonic() + REREGISTER_WAIT
            while True:
                try:
                    self.connect_daemon()
                    return
                except DaemonError as exc:
                    if "already bound" not in str(exc) or time.monotonic() > deadline:
                        raise
                    time.sleep(0.05)

    def tool_token_registered(self, *, served: bool) -> None:
        """The daemon answered this bind's registration of the tool token: `served`
        says whether it serves comms' tools now. A port that acts on it overrides this."""

    # ------------------------------------------------------------------ start attempts
    def record_read(self) -> tuple:
        """The port's one read of its thread record or session file: (none | recorded |
        unreadable, the id or None).

        Kept for a port whose launch reads its record. Neither the codex nor the
        opencode wrapper calls this, `read_for_register` or `read_for_attempt`: each
        launch creates its own thread or session and reads no id from the record, as a
        Claude launch starts a new session."""
        raise NotImplementedError

    def begin_attempt(self) -> None:
        """A run of the port's start path begins."""
        self._attempt_no += 1

    def read_for_register(self) -> tuple:
        """The read `register` reports, made for the attempt that follows it."""
        read = self._pinned_read if self._pinned_read is not None else self.record_read()
        self._attempt = (self._attempt_no + 1, read)
        self._registered = read
        return read

    def held_for_register(self, outcome_recorded, session_id) -> None:
        """`register` reported an id the adapter already holds."""
        self._registered = (outcome_recorded, session_id)

    def read_for_attempt(self) -> tuple:
        """The current attempt's one read of the record: the one `register` made for
        it, else a new one. When it differs from what `register` reported, the adapter
        registers again before it acts, so the daemon gates the backlog on what is
        true now and mail handed on the stale report is dropped, never injected."""
        attempt, self._attempt = self._attempt, None
        if attempt is not None and attempt[0] == self._attempt_no:
            read = attempt[1]
        else:
            read = self.record_read()
        if self._registered is not None and read != self._registered:
            self.log.info("the record for %s changed since it registered (%s, now %s); "
                          "registering again before anything is resumed, loaded or "
                          "started", self.agent.qualified, self._registered[0], read[0])
            self._pinned_read = read
            try:
                self.reregister()
            finally:
                self._pinned_read = None
                self._attempt = None
        return read

    def report_ready(self, source: str) -> None:
        """A session start, clear, compaction or resume (`source`): `ready` with that
        source, once. One that comes while the adapter is not bound is sent right after
        the next register's answer."""
        with self._lock:
            identity = self.identity if not self.offline else None
            if not identity:
                self._owed_ready = source
                return
        if not self.notify_activity(identity, kind=ACTIVITY_READY, source=source):
            with self._lock:
                self._owed_ready = source

    def report_refresh(self) -> None:
        """The session report changed (a first turn ended, a server restarted): an
        `activity` with no kind, which releases nothing."""
        with self._lock:
            identity = self.identity
        if identity and not self.offline:
            self.notify_activity(identity)

    def report_turn_start(self) -> None:
        """A turn started, whoever started it: `activity` with no kind."""
        self.report_refresh()

    # ------------------------------------------------------------------ turn ends
    def owe_unhandled(self, ids) -> None:
        """Ids whose digests the next `turn_ended` names `unhandled`: a digest whose
        turn ended without completing and was not reported at once, or one that went
        into a turn the port could not identify."""
        with self._lock:
            for mid in ids:
                if str(mid) not in self.unhandled_owed:
                    self.unhandled_owed.append(str(mid))

    def report_turn_end(self, handled=(), unhandled=(), *,
                        hand_in_failed: bool = False) -> None:
        """A turn of the agent ended: the ids of the digests it completed (`handled`)
        and of those it ended without completing (`unhandled`), the owed ones included.

        `turn_ended` goes out with the digests that hold them on this binding, and the
        daemon acks the handled ones and puts the others' rows back to waiting. The ids
        stop being held first, so the daemon may hand an unhandled one again at once. A
        digest named in both lists is unhandled, and so is every id of it: replay is the
        safe direction. An id no digest of this binding holds is left out; a handled one
        stays answered, and is acked when the daemon hands it again (`reopen`). A
        `turn_ended` that can't be sent is dropped: the binding's end puts every row it
        held back to waiting. One the daemon refused or didn't answer is owed, and
        `reopen` sends it again with the same marks."""
        handled = [str(m) for m in handled]
        with self._lock:
            owed = list(self.unhandled_owed)
            unhandled = list(dict.fromkeys(
                [*owed, *(str(m) for m in unhandled)]))
            self.unhandled_owed = []
            identity = self.identity
            self.held_ids.difference_update(handled)
            self.held_ids.difference_update(unhandled)
            back = {self.in_hand.digest[m] for m in unhandled if m in self.in_hand.digest}
            back |= {self.digest_of[m] for m in unhandled if m in self.digest_of}
            failed = [m for m in handled
                      if m in unhandled or self.in_hand.digest.get(m) in back
                      or self.digest_of.get(m) in back]
            handled = [m for m in handled if m not in failed]
            self.in_hand.end([*unhandled, *failed], answered=False)
            acked = self.in_hand.end(handled, answered=True) - back
            acked |= {self.digest_of[m] for m in handled if m in self.digest_of} - back
            for mid in (*handled, *unhandled, *failed):
                self.digest_of.pop(mid, None)
            client, binds = self._daemon, self.in_hand.binds
        for mid in handled:
            self.marks.pop(mid, None)
        if identity:
            self._send_report(identity, {"handled": sorted(acked), "unhandled": sorted(back),
                                         "hand_in_failed": hand_in_failed and not owed},
                              client, binds)
        self._wake.set()

    def _send_report(self, identity, report: dict, client, binds: int) -> bool:
        """`turn_ended` for one report (`handled` and `unhandled` digest ids, and its
        marks `hand_in_failed` and `answered`), on `client`, the connection of the
        binding whose bind count was `binds`, with the session report. True when the
        daemon took it: its handled digests' answered ids are settled. With no
        connection it is dropped (the binding's end puts its rows back); refused or
        unanswered, it is owed to this binding and `reopen` sends it again."""
        if client is None or not client.connected:
            self.log.info("turn end for %s not reported: not connected; the binding's "
                          "end puts its rows back", identity)
            return False
        fields = {"identity": identity, "handled": list(report["handled"]),
                  "unhandled": list(report["unhandled"]),
                  **self.session_report(register=False)}
        if report.get("hand_in_failed"):
            fields["hand_in_failed"] = True
        if report.get("answered"):
            fields["answered"] = True
        try:
            client.call("turn_ended", fields)
        except DaemonOffline as exc:
            self.log.info("turn end for %s not reported: %s; the binding's end puts its "
                          "rows back", identity, exc)
            return False
        except DaemonError as exc:
            self.log.warning("turn end for %s not reported: %s; it is sent again",
                             identity, exc)
            with self._lock:
                if binds == self.in_hand.binds:
                    self._owed_reports.append(dict(report))
                    self.in_hand.wait(self.retry_delay() or FLUSH_RETRY)
            return False
        self.in_hand.acked(report["handled"], binds)
        return True

    # ------------------------------------------------------------------ reply enforcement
    @property
    def reply_ledger(self) -> owed_mod.Ledger:
        """The ledger of owed replies (`replies.ledger`)."""
        return self.replies.ledger

    @property
    def blocked(self) -> bool:
        """Whether a reminder holds the turn now."""
        return self.replies.blocked

    @property
    def turn_blocks(self) -> int:
        """This adapter's own reminders in the running turn (0 or 1)."""
        return self.replies.turn_blocks

    def reply_check(self, fields: dict) -> owed_mod.Decision:
        """The Claude shim's steps for one turn end, through the same `owed` query: a
        boundary (`block` None) or a block whose reason is `owed.reminder_text`.

        `fields` are the turn end's facts as a Stop hook gives them; the port's
        `stop_facts` supplies what its harness's turn end lacks, and only once a debt
        is open. Every missing or failed fact returns a boundary with every pending
        mark voided; nothing here raises. `dropped` lists the debts counted and dropped
        at this turn end, already recorded with the daemon as `unanswered`. The caller
        delivers the reminder and calls `mark_blocked` once it is in front of the model.
        """
        return self.replies.check(fields)

    def stop_facts(self, fields: dict) -> dict:
        """The turn end's facts with what the port's harness does not give filled in:
        `stop_hook_active`, `task_types` and `crons`. A fact the port cannot read is
        left out, and the turn ends with no reminder. Called outside the lock, and only
        when a debt is open."""
        return fields

    def _query_owed(self, identity: str, authors: dict, referents: list) -> dict:
        """The daemon's `owed` query on a short connection of its own, with the shim's
        timeout. Raises on any failure. It names the highest id this binding
        reported `injected`, which the daemon may not have read yet."""
        with self._lock:
            through = self.in_hand.injected_high
        return binding.query_owed(self.socket_path, identity, authors, referents,
                                  client_type=DaemonClient, through=through)

    def mark_blocked(self, names) -> None:
        """The reminder is in front of the model and holds the turn: the named debts
        are pending, and this turn has had its one reminder."""
        self.replies.mark_blocked(names)

    def clear_block(self) -> None:
        """A turn end, or what resolves a reminder: every pending mark not already
        settled is voided, and the next turn may be reminded again."""
        self.replies.clear_block()

    def owed_session_changed(self, source: str, session_id) -> None:
        """A clear empties the debts; a resume empties those injected into another
        session. While a reminder holds the turn, a startup, resume or clear resolves
        it, as on the shim; a compaction resolves nothing."""
        if self.replies.session_changed(source, session_id):
            self.clear_block()


    # ------------------------------------------------------------------ injection
    def _flush_loop(self) -> None:
        while not self._stop.is_set():
            self._wake.wait(0.2)
            self._wake.clear()
            if self._stop.is_set():
                return
            try:
                self.reopen()
            except Exception:      # nor does a bad reopen
                self.log.exception("reopen failed for %s", self.agent.qualified)
            try:
                self.flush()
            except Exception:      # a bad flush never takes the adapter down with it
                self.log.exception("flush failed for %s", self.agent.qualified)

    def reopen(self) -> None:
        """Settle what the daemon handed again of what this launch has in hand, and send
        again the turn ends it refused or didn't answer. Nothing while offline: at a
        reconnect the daemon hands the rows before the new connection is installed.

        The owed reports go first, in the order they came to be owed, each with its own
        marks. One refused again holds no other back: it goes to the end, behind those
        sent meanwhile, and each settles only its own digests. Then each copy, one
        message at a time, is taken into a digest of this binding (`open_digest`),
        and its message is looked up where it stands now, since its turn may have ended
        meanwhile: still held, the digest is its own and its turn's end acks it;
        answered, `turn_ended` acks the digest at once, marked `hand_in_failed`, which
        settles only; neither, the copy goes in as new mail, without asking the daemon
        when that is known first. A copy the daemon leaves out is forgotten. A held or
        answered copy is reported `injected` with no text, so `explain` and the reply
        reminders see it as in, when it is above every id reported on this binding.

        An answer read under an earlier bind does not count. No connection, a refusal or
        no answer keeps the copy or the report, and the next try waits `retry_delay()`."""
        with self._lock:
            if self.offline or self._stop.is_set() or not self.in_hand.may_try():
                return
            client, binds, identity = self._daemon, self.in_hand.binds, self.identity
            owed, self._owed_reports = self._owed_reports, []
            copies = self.in_hand.copy_ids()
        for report in owed:
            self._send_report(identity, report, client, binds)
        failed = False
        for mid in copies:
            with self._lock:
                if binds != self.in_hand.binds:
                    return
                payload = self.in_hand.take_copy(mid)
                if payload is not None:
                    self._queue_new(payload)
                    continue
                if mid not in self.in_hand.copies:
                    continue
            try:
                if client is None or not client.connected:
                    raise DaemonOffline("comms offline: not connected to the daemon")
                opened = client.call("open_digest", {"ids": [mid]})
            except DaemonOffline as exc:
                self.log.info("copy %s of %s not reopened (%s); kept", mid, identity, exc)
                failed = True
                break
            except DaemonError as exc:
                self.log.warning("copy %s of %s not reopened: %s; kept", mid, identity,
                                 exc)
                failed = True
                continue
            if not self._settle_copy(identity, mid, opened or {}, client, binds):
                return
        if failed:
            self.in_hand.wait(self.retry_delay() or FLUSH_RETRY)

    def _settle_copy(self, identity, mid: str, opened: dict, client, binds: int) -> bool:
        """The daemon opened a digest for the copy of `mid`: act on where its message
        stands now. False when a bind came since and the step must end."""
        digest = opened.get("digest")
        with self._lock:
            outcome = self.in_hand.reopened(mid, opened, binds)
            if outcome == binding.STALE:
                return False
            if outcome == binding.NEW:
                payload = self.in_hand.take_copy(mid)
                if payload is not None:
                    self._queue_new(payload)
                return True
            if outcome == binding.GONE:
                self.log.info("copy %s of %s is left out: withdrawn, expired or acked",
                              mid, identity)
                return True
            if outcome == binding.HELD:
                self.digest_of[mid] = digest
            tell = self.in_hand.injected(mid, copy_digest=digest)
        if tell and client is not None and client.connected:
            client.notify("injected", {"identity": identity, "digest": digest})
        if outcome == binding.ANSWERED:
            self.log.info("copy %s of %s was answered already; it is acked", mid,
                          identity)
            self._send_report(identity, {"handled": [digest], "unhandled": [],
                                         "hand_in_failed": True}, client, binds)
        else:
            self.log.info("copy %s of %s is still in its turn; that turn's end acks "
                          "digest %s", mid, identity, digest)
        return True

    def _queue_new(self, payload) -> None:
        """A copy whose message is neither held nor answered goes in as new mail. Called
        under the lock."""
        mid = str(payload["message_id"])
        if mid in self.held_ids:
            return
        self.held_ids.add(mid)
        self.queue.append(payload)
        self._wake.set()

    def flush(self) -> str | None:
        """ONE flush path. Backlog coalesces into one digest; live messages arrive one
        at a time and take the same path. Nothing is delivered while catch-up is still
        arriving, while the adapter is offline (a new binding's client is not installed
        yet), while the port says it can't take a digest, or, for a port that holds one
        delivery at a time, while a delivery is running.

        The batch's digest is opened with the daemon first, and only the ids its answer
        keeps are rendered. With the daemon gone the batch is dropped (its rows wait
        again with the binding's end); a refused or unanswered open puts it back.

        An exception out of `deliver` that the port did not turn into `REQUEUE` leaves
        here: the taken batch is dropped and replays at the next registration. A
        `REQUEUE` after this adapter stopped holding the name the batch was injected
        under drops it too: an adapter with no claim injects nothing addressed to one,
        and the daemon has re-pended those ids for the name's next holder."""
        with self._lock:
            if (self.replaying or self.offline or not self.queue or not self.can_inject()
                    or (self.ONE_AT_A_TIME and self._running)):
                return None
            # A row released from the queue (`held: true`) never goes into a running
            # turn: it waits in the queue, in id order, for the turn's end.
            takes_held = self.may_take_held()
            batch = sorted((p for p in self.queue if takes_held or not p.get("held")),
                           key=lambda p: int(p["message_id"]))
            if not batch:
                return None
            self.queue = [p for p in self.queue if not takes_held and p.get("held")]
            notice, self.replay_notice = self.replay_notice, None
            identity = self.identity
            binds = self.in_hand.binds
            if self.ONE_AT_A_TIME:
                self._running = True
        batch, rest = first_hand(batch)
        if rest:
            with self._lock:
                if binds == self.in_hand.binds:
                    self.queue = rest + self.queue
                    if invocation_of(batch[0]) is not None and notice is not None:
                        self.replay_notice = notice
            if invocation_of(batch[0]) is not None:
                notice = None
            self._wake.set()
        batch = self._open_batch(batch, notice, binds=binds)
        if not batch:
            if self.ONE_AT_A_TIME:
                with self._lock:
                    self._running = False
            return None
        ids = tuple(str(p["message_id"]) for p in batch)
        high = max(int(mid) for mid in ids)
        try:
            text = render_digest(batch, notice, self.agent.directors, clock=self.clock,
                                 policy=self._policy_directors())
            mark = self.marks[str(high)] = self.claims.hold_mark()
            self._digests[str(high)] = ids
            self._batches[str(high)] = batch
            report = invocation_of(batch[0]) if batch else None
            if report is None:
                receipt = self.deliver(text, high, identity, len(batch))
            elif takes_report_kind(self.deliver):
                receipt = self.deliver(text, high, identity, len(batch), report=report,
                                       report_kind=report_kind_of(batch[0]))
            else:
                receipt = self.deliver(text, high, identity, len(batch), report=report)
        except BaseException:
            self.release_held(ids)         # dropped: it replays at the next registration
            raise
        finally:
            self._digests.pop(str(high), None)
            self._batches.pop(str(high), None)
            if self.ONE_AT_A_TIME:
                with self._lock:
                    self._running = False
        if receipt is REQUEUE and not self.claims.may_advance(mark):
            self.marks.pop(str(high), None)
            self.release_held(ids)
            self.log.info("a delivery for %s through %s did not complete and the name has "
                          "been released since; the batch is dropped, not requeued",
                          identity, high)
            return None
        if receipt is REQUEUE:
            with self._lock:               # nothing was delivered: put it back, in order
                self.in_hand.release(ids)
                if binds == self.in_hand.binds:
                    self.queue = batch + self.queue
                    self.replay_notice = notice or self.replay_notice
            delay = self.retry_delay()
            if delay:
                time.sleep(delay)
            self._wake.set()
            return None
        with self._lock:
            self.injected.append(text)
            # A receipt: the model has the digest, so its owed replies open now. The
            # ledger checks each payload's sender, mark and age.
            now = self.clock()
            directors = tuple(getattr(self.agent, "directors", None) or ())
            session_id = self.mirror_session()
            for p in batch:
                self.reply_ledger.open(p, directors, session_id, now,
                                       policy=self._policy_directors())
        self.on_delivered(text, high, identity, len(batch), receipt)
        if not self.HOLDS_UNTIL_TURN_ENDS:
            self.release_held(ids)         # the digest's turn ended inside `deliver`
        return text

    def _open_batch(self, batch: list, notice, *, binds: int | None = None) -> list:
        """`open_digest` for a taken batch: the payloads the answer keeps, each id
        mapped to the digest and held by the launch (`in_hand`). Empty when nothing is
        left to render: the daemon dropped every id, the daemon is gone (the batch is
        dropped), or the open was refused or unanswered (the batch is put back, after
        the retry wait).

        `binds` is the bind count read when the batch left the queue (now, when not
        given). After a bind since, the batch is dropped unsent and changes nothing of
        the new binding's, which hands its rows again."""
        ids = [str(p["message_id"]) for p in batch]
        with self._lock:
            if binds is None:
                binds = self.in_hand.binds
            stale = binds != self.in_hand.binds
        if stale:
            self.log.info("a bind came since the batch for %s left the queue; it is "
                          "dropped, and the new binding hands its rows", self.identity)
            return []
        try:
            opened = self.open_digest(ids)
        except DaemonOffline as exc:
            self.log.info("digest for %s not opened (%s); its rows wait again for the "
                          "next binding", self.identity, exc)
            with self._lock:
                if binds == self.in_hand.binds:
                    self.release_held(ids)
            return []
        except (DaemonError, DaemonTimeout) as exc:
            self.log.warning("digest for %s not opened: %s; the batch is put back",
                             self.identity, exc)
            with self._lock:
                if binds == self.in_hand.binds:
                    self.queue = batch + self.queue
                    self.replay_notice = notice or self.replay_notice
            delay = self.retry_delay()
            if delay:
                time.sleep(delay)
            self._wake.set()
            return []
        kept = {str(mid) for mid in opened.get("ids") or ()}
        digest = opened.get("digest")
        dropped = [mid for mid in ids if mid not in kept]
        with self._lock:
            if not self.in_hand.take(kept, digest, binds):
                self.log.info("a bind came since the batch for %s left the queue; it "
                              "is dropped, and the new binding hands its rows",
                              self.identity)
                return []
            if dropped:
                self.held_ids.difference_update(dropped)
            for mid in kept:
                self.digest_of[mid] = digest
            if kept:
                self._opened[max(kept, key=int)] = digest
                while len(self._opened) > 64:
                    self._opened.pop(next(iter(self._opened)))
        if dropped:
            self.log.info("digest for %s leaves out %s: withdrawn, expired or already "
                          "acked", self.identity, ", ".join(dropped))
        return [p for p in batch if str(p["message_id"]) in kept]

    # ------------------------------------------------------------------ the held ids
    def digest_ids(self, high) -> tuple:
        """Every message id of the digest whose high id is `high`, while the base's
        `deliver` call for it runs (for the port's `TurnLedger`)."""
        return self._digests.get(str(high), (str(high),))

    def digest_batch(self, high) -> list:
        """The payloads of the digest whose high id is `high`, while `deliver` runs."""
        return list(self._batches.get(str(high), ()))

    def hand_name(self, high) -> int | None:
        """The digest the batch whose high id is `high` was opened as, while the launch
        holds it: the name its hand keeps, whatever bind came since."""
        return self.in_hand.name_of(high)

    def release_held(self, ids) -> None:
        """A digest's turn ended, completed or not, or its batch was dropped, raised or
        put back: exactly its ids stop being held, so the daemon may hand any of them
        again, and the launch no longer has them in hand (a copy of one goes in as new
        mail)."""
        with self._lock:
            self.held_ids.difference_update(str(mid) for mid in ids)
            self.in_hand.release(ids)

    # ------------------------------------------------------------------ the port's hooks
    def mirror_session(self) -> str | None:
        """The session the port runs now ("" for a blank anchor), or None when the
        port cannot say. A delivered digest's owed replies are opened against it."""
        return None

    def start_port(self) -> None:
        """Bring the port up, after the bind and before the threads start."""

    def can_inject(self) -> bool:
        """Whether the port can take a digest now. Called under the lock."""
        return True

    def may_take_held(self) -> bool:
        """Whether a payload released from the queue (`held: true`) may go now: only
        while no turn runs. A port that delivers only into an idle
        session answers True. Called under the lock."""
        return True

    def deliver(self, text: str, high: int, identity, count: int, *, report=None,
                report_kind=None):
        """Put the digest in front of the model. `REQUEUE`, or a receipt.

        `report` is the invocation id when the digest is one granted send, and
        `report_kind` that send's kind: `finding` when more may follow, `report` for the
        final one that ends the call (`report_kind_of`). A port that hands the digest to
        a turns session passes them on when that session's method accepts them. The base
        calls this with `report` only when the digest has one, so a port that has not
        taken the keyword still receives ordinary mail, and with `report_kind` beside it
        only when this method accepts that keyword (`takes_report_kind`), so a port that
        takes `report` alone still receives the granted send.
        """
        raise NotImplementedError

    def on_delivered(self, text: str, high: int, identity, count: int, receipt) -> None:
        """After the base recorded a delivered digest."""

    def retry_delay(self) -> float:
        """Seconds to wait after a `REQUEUE` before the next try. Read at call time.

        Every port answers a positive wait outside tests. A set wake runs the next flush
        at once, so a `REQUEUE` with no wait retries as fast as the port can fail."""
        return FLUSH_RETRY

    def supervise_port(self) -> bool:
        """The port's turn in each supervision pass. False when it already waited out
        its own backoff, so the pass starts again at once."""
        return True

    def stop_before_unbind(self) -> None:
        """Called by `stop()` before the daemon connection closes."""

    def stop_after_unbind(self) -> None:
        """Called by `stop()` after the daemon connection closes."""

    def registered_detail(self) -> str:
        """Appended inside the parentheses of the "registered as" log line."""
        return ""

    def session_report(self, *, register: bool) -> dict:
        """The port's evidence for the daemon's cache clock, sent with `register`
        (`register=True`) and every `activity`: the session or thread id, the root its
        harness keeps that record under (`cache_source`), whether a turn of it has
        ended (`turned`), and, on `register` only, `new_session`. A key left out says
        nothing; the daemon keeps what it had."""
        return {}


__all__ = ["ACTIVITY_READY", "ACTIVITY_TURN", "FLUSH_RETRY", "REREGISTER_WAIT", "REQUEUE",
           "SOURCE_CLEAR", "SOURCE_COMPACT", "SOURCE_RESUME", "SOURCE_STARTUP",
           "TURN_COMPLETED", "HarnessAdapter", "TurnLedger", "launch_stamp"]
