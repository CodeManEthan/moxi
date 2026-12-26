"""comms' adapter for a tool in the person's own terminal, behind turns' terminal host
(`moxi-turns-terminal-host`), which `moxi comms terminal` starts.

A message handed to such a terminal is either seen there or known to somebody. Its state
is the daemon's, in comms.db (`hands`), and this adapter keeps none: it binds with
`asks: true` and asks the daemon before each step, puts one message at a time into the
conversation the terminal shows, through turns (`Session.put_in`), and reports what the
host saw of it (`Session.shown`). Once sent, a message is never sent again by itself.

What it shares with the other hosted adapters (`HostedAdapter`, through `AcpAdapter`):
the bind, the claim, finding the host's session by its pid, the watch of its turns, the
turn reports and the end. A turn's end is reported with no message ids, since no digest
belongs to it, and the session offers no stop handler, so there is no reply reminder.
What it doesn't run: the queue, `flush`, `reopen`, `open_digest` and `binding.InHand`,
which are the digest adapters'. A message that went in is the daemon's open row, and a
restart of either side brings it back at the next question.

**What it keeps.** The ids the daemon pushed it (only the ids: the payload comes with
the daemon's `go`), cleared before each bind is sent, so a message pushed between the
bind's answer and its install still goes in; and, for the report of a sighting, the text
it put in, while this process has it.

**The loop.** Once after each install, also with no mail (that is how an open hand from
before comes back); then every `STEP_S` while an id waits or a hand is open, and at once
after a push and after a hand has ended. With neither mail nor a hand it asks nothing.
One step:

  1. `put_in()` with no text: can the host take a text now? No answer is a no, with that
     as its reason;
  2. `hand_next` with that answer and the lowest id it was pushed: `look` (an open hand
     of this launch), `go` (the message, moved to `hands`, and the hand's number), `drop`
     (forget the id and name the next) or `nothing`;
  3. for `look`, `shown(ref)`, reported as it came (`hand_report`); for `go`, the text
     once, with the hand's number as its ref (`put_in(text, ref, sender)`). A refusal is
     reported refused. Taken, no answer or an exception: the next `shown(ref)` decides.
     A `shown` that raises reports nothing: nobody looked.

After a refusal that would come again (`MINUTE_CODES`, a text turns itself won't take,
or a second `never-had-it` in a row for one message) the next question waits
`REFUSED_WAIT_S`, and a new bind doesn't cut that short: the daemon puts the message
back and pushes it again at once, so this wait is what keeps the tries slow.

The text of one message is rendered as every other harness renders a message
(`render_message`: its frame line, which names the sender and the message id, the body
inside it and the closing line), and its `sender` is the author's qualified name
(`digest_senders`). Interrupt mail waits for the turn's end like any other, and every
bind says so (`takes_steer` false), so a sender's `--interrupt` is told. Permission
questions are never answered.

**An older daemon** binds without answering `asks: true`. The bind is then let go: at
the launch, before the host starts (`OlderDaemon`, exit 75); after a restart, the
session stays unbound and tries again as after any lost connection.
"""

from __future__ import annotations

import logging
import threading
import time

from ..client import DaemonClient, DaemonError, DaemonOffline, DaemonTimeout
from ..config import ConfigError
from . import binding
from .acp import AcpAdapter, opencode_evidence
from .claude_shim import digest_senders, render_message
from .harness import DroppedAfterAnswer
from .hosted import FIND_STEP, WAIT_RETRY

log = logging.getLogger("comms.terminal.adapter")

#: How often the loop asks while mail waits or a hand is open, in seconds.
STEP_S = 2.0
#: How long the loop waits after a refusal that would come again, in seconds.
REFUSED_WAIT_S = 60.0
#: The refusal codes of turns' terminal host that would come again at once.
MINUTE_CODES = ("tool-refused", "ref-ended")
#: The `hand_report` states (`unseen.REPORTS`).
SHOWN, REFUSED, NEVER_HAD_IT, NOT_YET = "shown", "refused", "never-had-it", "not-yet"
#: turns' answers (`moxi_turns.results`): `put_in`'s, and `shown`'s.
TAKEN, CAN = "taken", "can"
#: The state of a hand the daemon holds open.
OPEN = "open"
#: What a launch says to a daemon that binds without answering `asks: true`.
OLDER_DAEMON = "comms' daemon is older than this command. Restart it, then launch again."


class OlderDaemon(DaemonOffline):
    """The daemon bound without answering `asks: true`: it is older than this command.
    Nothing stays bound, and the launch ends as when the daemon is down."""


class TerminalAdapter(AcpAdapter):
    """One terminal session's comms: the hosted binding, with the daemon asked before
    each text that goes into the terminal."""

    log = log

    def __init__(self, agent, *, socket_path=None, find=None,
                 harness_pid: int | None = None, claim_socket=None, alive=None,
                 on_bound=None, autoreconnect: bool = True, backoff=None,
                 status_sink=None, clock=time.time, comms_path: str | None = None,
                 comms_path_class: str | None = None, layer_one: bool = True,
                 exit_hook=None, wait_retry_s: float = WAIT_RETRY,
                 find_step_s: float = FIND_STEP, wait_when_held: bool = False,
                 launched=None, sessions=None, read_opencode=opencode_evidence,
                 ask_clock=time.monotonic, step_s: float = STEP_S,
                 refused_wait_s: float = REFUSED_WAIT_S):
        #: The loop's clock (seconds, monotonic) and its two waits.
        self.ask_clock = ask_clock
        self.step_s = step_s
        self.refused_wait_s = refused_wait_s
        #: The ids the daemon pushed this launch since its last bind was sent.
        self.pushed: set[str] = set()
        #: The text put in under each hand this process put in, for the report of its
        #: sighting.
        self.texts: dict[int, str] = {}
        #: The open hand the last answer named, while it stays open.
        self.open_hand: int | None = None
        #: Whether an install's question is still to be asked; when the next question
        #: may be asked, and before when none may (the wait after a refusal).
        self._ask_once = False
        self._next_at = 0.0
        self._quiet_until = 0.0
        #: How many pushes and installs came, and how many before the running step: one
        #: that came during a step makes its next question come at once.
        self._nudges = 0
        self._nudges_seen = 0
        #: The message whose last report was `never-had-it`.
        self._never: str | None = None
        #: The last daemon error the loop logged, so each is said once.
        self._said: str | None = None
        super().__init__(
            agent, socket_path=socket_path, find=find, harness_pid=harness_pid,
            claim_socket=claim_socket, alive=alive, on_bound=on_bound,
            autoreconnect=autoreconnect, backoff=backoff, status_sink=status_sink,
            clock=clock, comms_path=comms_path, comms_path_class=comms_path_class,
            layer_one=layer_one, exit_hook=exit_hook, wait_retry_s=wait_retry_s,
            find_step_s=find_step_s, wait_when_held=wait_when_held, launched=launched,
            sessions=sessions, read_opencode=read_opencode)

    def takes_steer(self) -> bool:
        """False, from the first bind on, before the session is found too: this
        adapter puts a message in only when the tool can take one, so none goes into a
        running turn. The session report tells it (`HostedAdapter.session_report`)."""
        return False

    # ------------------------------------------------------------------ the bind
    def connect_daemon(self) -> None:
        """Bind the name with `asks: true`. The pushed ids are cleared before the bind
        is sent; what the daemon pushes from its answer on is kept, before the install
        too. A daemon that doesn't answer `asks: true` is older: the bind is let go and
        `OlderDaemon` raised."""
        def register(client):
            with self._lock:
                self.pushed = set()
                self.open_hand = None
            return client.bind(name=self.agent.name, scope=self.agent.scope,
                               global_=self.agent.scope == "global",
                               project=self.agent.scope, adapter=self.KIND,
                               report=self.session_report(register=True),
                               claim=self.claims.key, work_dir=self.work_dir(),
                               launch=self.launcher_request.value(), asks=True,
                               steering=self.steering())

        def accept(resp):
            qualified = resp["identity"]["qualified"]
            if qualified != self.agent.qualified:
                raise ConfigError(
                    f"the daemon bound this registration as {qualified!r} but the roster "
                    f"calls it {self.agent.qualified!r}.")
            if resp.get("asks") is not True:
                raise OlderDaemon(OLDER_DAEMON)

        def install(client, resp):
            with self._lock:
                self._daemon = client
                self._ask_once = True
                self._nudges += 1
                self._next_at = max(self.ask_clock(), self._quiet_until)
            self._wake.set()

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
        self.log.info("registered as %s (tier %s, adapter %s, asks)", self.identity,
                      self.tier, self.KIND)
        with self._lock:
            owed, self._owed_ready = self._owed_ready, None
        if owed:
            self.report_ready(owed)

    def _on_push(self, method: str, params: dict) -> None:
        """A pushed message's id is kept, whatever the claim's state and however often
        it comes: a message put back arrives as a new push. Its payload comes with the
        daemon's `go`."""
        if method != "deliver":
            super()._on_push(method, params)
            return
        mid = str((params.get("payload") or {}).get("message_id") or "")
        if not mid.isdigit():
            return
        with self._lock:
            self.pushed.add(mid)
            self._nudges += 1
            self._next_at = max(self.ask_clock(), self._quiet_until)
        self._wake.set()

    # ------------------------------------------------------------------ the digest path
    def flush(self) -> str | None:
        """Never: this adapter's mail goes by the loop, one message at a time."""
        return None

    def reopen(self) -> None:
        """Never: an open hand comes back by the daemon's answer, not by `InHand`."""

    # ------------------------------------------------------------------ the loop
    def _flush_loop(self) -> None:
        """The adapter's one loop: a step when one is due, else a wait."""
        while not self._stop.is_set():
            self._wake.wait(self._delay())
            self._wake.clear()
            if self._stop.is_set():
                return
            try:
                if self._due():
                    self.step()
            except Exception:                                 # noqa: BLE001
                self.log.exception("a step for %s failed", self.agent.qualified)
                self._after(self.step_s)

    def _delay(self) -> float:
        """How long the loop waits before it looks again: until the next question is
        due, and at most `step_s`. With nothing to ask, `step_s`: a push, an install and
        the session's finding each wake the loop."""
        with self._lock:
            if not self._asking():
                return self.step_s
            left = self._next_at - self.ask_clock()
        return min(max(left, 0.01), self.step_s)

    def _asking(self) -> bool:
        """Under the lock: the session is found, the binding is installed, and mail
        waits, a hand is open or an install's question is owed."""
        if (self.offline or self._daemon is None or self.session is None
                or self.gone.is_set()):
            return False
        return bool(self._ask_once or self.pushed or self.open_hand is not None)

    def _due(self) -> bool:
        """Whether a question is due now (`_asking`), and its time has come."""
        with self._lock:
            return self._asking() and self.ask_clock() >= self._next_at

    def _after(self, delay: float) -> None:
        """The next question comes `delay` seconds from now, at once if a push or an
        install came during the step, and never before the wait after a refusal has
        passed."""
        with self._lock:
            if self._nudges != self._nudges_seen:
                delay = 0.0
            self._next_at = max(self.ask_clock() + delay, self._quiet_until)
        self._wake.set()

    def _wait_a_minute(self) -> None:
        with self._lock:
            self._quiet_until = self.ask_clock() + self.refused_wait_s
            self._next_at = max(self._next_at, self._quiet_until)

    def step(self) -> None:
        """One question to the daemon and what it answers, as the module's docstring
        says."""
        with self._lock:
            self._ask_once = False
            self._nudges_seen = self._nudges
            client, session = self._daemon, self.session
            lowest = min(self.pushed, key=int) if self.pushed else None
        can, code, reason = self._can(session)
        params: dict = {"can": can}
        if code is not None:
            params["code"] = code
        if reason is not None:
            params["reason"] = reason
        if lowest is not None:
            params["message_id"] = lowest
        answer = self._call(client, "hand_next", params)
        if answer is None:
            return
        do = answer.get("do")
        if do == "look":
            self._look(client, session, answer)
        elif do == "go":
            self._go(client, session, answer)
        elif do == "drop":
            with self._lock:
                self.pushed.discard(str(answer.get("message_id")))
            self.log.info("message %s isn't this session's to send (%s); it is forgotten",
                          answer.get("message_id"), answer.get("reason"))
            self._after(0.0)
        else:
            with self._lock:
                self.open_hand = None
            self._after(self.step_s)

    def _can(self, session) -> tuple:
        """`put_in` with no text: (can, code, reason), turns' code and reason as they
        came; one that raises is a no, with the reason in plain words."""
        try:
            put = session.put_in()
        except Exception as exc:                              # noqa: BLE001
            return False, None, f"its terminal host didn't answer ({exc})"
        if getattr(put, "state", None) == CAN:
            return True, None, None
        return False, getattr(put, "code", None), getattr(put, "reason", None)

    def _call(self, client, method: str, params: dict) -> dict | None:
        """One call to the daemon. An error answer means nothing changed there: it is
        logged once, and the next step tries again; a lost connection waits for the next
        bind, whose question comes at its install."""
        try:
            answer = client.call(method, params)
        except DaemonOffline as exc:
            self.log.info("%s for %s not asked: %s", method, self.agent.qualified, exc)
            return None
        except (DaemonError, DaemonTimeout) as exc:
            said = f"{method}: {exc}"
            if said != self._said:
                self._said = said
                self.log.warning("the daemon refused %s for %s: %s; the next step tries "
                                 "again", method, self.agent.qualified, exc)
            self._after(self.step_s)
            return None
        self._said = None
        return answer if isinstance(answer, dict) else {}

    def _look(self, client, session, answer: dict) -> None:
        """An open hand of this launch: `shown(ref)`, and its answer reported."""
        hand = int(answer["hand"])
        mid = str(answer.get("message_id"))
        with self._lock:
            self.open_hand = hand
            self.pushed.discard(mid)
        try:
            seen = session.shown(str(hand))
        except Exception as exc:                              # noqa: BLE001
            self.log.info("shown for hand %s of %s didn't answer (%s); asked again", hand,
                          self.agent.qualified, exc)
            self._after(self.step_s)
            return
        state = getattr(seen, "state", None)
        why = getattr(seen, "reason", None) or getattr(seen, "code", None)
        minute = False
        if state == SHOWN:
            self._report(client, hand, mid, SHOWN, text=self.texts.get(hand))
            return
        if state == REFUSED:
            minute = getattr(seen, "code", None) in MINUTE_CODES
            self._report(client, hand, mid, REFUSED, reason=why, minute=minute)
            return
        if state == NEVER_HAD_IT:
            with self._lock:
                minute = self._never == mid
            self._report(client, hand, mid, NEVER_HAD_IT, minute=minute)
            return
        self._report(client, hand, mid, NOT_YET)

    def _go(self, client, session, answer: dict) -> None:
        """A message to put in: its text, once, under the hand's number."""
        hand = int(answer["hand"])
        mid = str(answer.get("message_id"))
        payload = answer.get("payload") or {}
        with self._lock:
            self.pushed.discard(mid)
            self.open_hand = hand
        text = render_message(payload, self.agent.directors, now=self.clock(),
                              policy=self._policy_directors(),
                              without_start_text=self._without_start_text())
        senders = digest_senders([payload])
        try:
            put = session.put_in(text, ref=str(hand), sender=senders[0] if senders else None)
        except ValueError as exc:
            self.log.warning("message %s for %s can't go in: %s", mid, self.agent.qualified,
                             exc)
            self._report(client, hand, mid, REFUSED, reason=f"turns won't take it: {exc}",
                         minute=True)
            return
        except Exception as exc:                              # noqa: BLE001
            self.log.info("put_in of message %s (hand %s) didn't answer (%s); the next "
                          "shown decides", mid, hand, exc)
            self.texts[hand] = text
            self._after(self.step_s)
            return
        if getattr(put, "state", None) == REFUSED:
            code = getattr(put, "code", None)
            self._report(client, hand, mid, REFUSED,
                         reason=getattr(put, "reason", None) or code,
                         minute=code in MINUTE_CODES)
            return
        self.texts[hand] = text
        self.log.info("message %s for %s went into its terminal as hand %s", mid,
                      self.agent.qualified, hand)
        self._after(self.step_s)

    def _report(self, client, hand: int, mid: str, state: str, *, reason=None,
                text=None, minute: bool = False) -> None:
        """`hand_report`, and the next question: at once once the hand has ended (a
        person may have ended it meanwhile), else after `step_s`; after a refusal that
        would come again, not before the minute."""
        params: dict = {"hand": hand, "state": state}
        if reason is not None:
            params["reason"] = str(reason)
        if text is not None:
            params["text"] = text
        with self._lock:
            if state == NEVER_HAD_IT:
                self._never = mid
            elif self._never == mid:
                self._never = None
        if minute:
            self._wait_a_minute()
        answer = self._call(client, "hand_report", params)
        if answer is None:
            return
        if answer.get("state") == OPEN:
            self._after(self.step_s)
            return
        with self._lock:
            self.open_hand = None
            self.texts.pop(hand, None)
        self.log.info("hand %s of %s (message %s) ended %s", hand, self.agent.qualified,
                      mid, answer.get("state"))
        self._after(0.0)


__all__ = [
    "MINUTE_CODES",
    "OLDER_DAEMON",
    "OlderDaemon",
    "REFUSED_WAIT_S",
    "STEP_S",
    "TerminalAdapter",
]
