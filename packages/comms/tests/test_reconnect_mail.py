"""Mail waiting for a harness adapter when it reconnects to the daemon is delivered once
the new connection is installed, and only once.

At a re-register the daemon answers `bind`, hands the waiting mail and pushes
`replay_complete` right after the answer. The adapter's reader thread queues the mail and
ends the catch-up, and that can happen before the registering thread installs the new
client. The flush holds while the adapter is offline, so the digest is opened on the new
client. Opened on the old, closed one it would be dropped, and the daemon, which counts
the id as handed to the live binding, would not hand it again until the next
registration.

Each test forces that order with no load: it holds the supervisor for a second between
the bind's answer and the install, while the mail waits. Both ports that flush through
`HarnessAdapter.flush` are driven: OpenCode and Codex.

Codex has a second path. While a turn runs, its interrupt mail goes into the turn by
`steer`, and that holds while the adapter is offline too. Mail the daemon releases at a
bind is marked held and never steers, so the steer's window is live interrupt mail that
arrives after the bind's answer and before the install; its test sends it then.

A register that replaces a live connection (`reregister`) closes the old one, and a
register declined after its connect closes the connection it opened. Either connection's
close handler runs on its own reader thread, which can be after a newer connection is
installed. That close leaves the installed binding online; each test holds the handler
until the install and then sends mail.

While a reregister waits for the daemon to drop the binding it replaces, the claim is
offline, and the adapter's supervisor must not register in that gap. Its test holds the
daemon's drop and gives the supervisor its turn there, once in each order: with the old
binding dropped (a supervisor that registers would bind the name first) and with it still
held (a supervisor that registers would be refused and put the claim in standby).
"""

from __future__ import annotations

import itertools
import threading
import time

import pytest
from conftest import LIVE_S, clock_reads_warm, reregister, wait_until

from moxi_comms import claimfile, codex_threads
from moxi_comms import daemon as daemon_mod
from moxi_comms.adapters import binding
from moxi_comms.adapters.codex import CodexAdapter
from moxi_comms.adapters.codex_roster import CodexAgent
from moxi_comms.client import DaemonError, DaemonOffline
from fake_turns import FakeSession, fake_find
from opencode_host_kit import hosted_adapter

FAST = 0.05
HOLD_S = 1.0
PASSWORD = "test-password"
MARK = "WAITING-AT-RECONNECT"


@pytest.fixture(autouse=True)
def _warm(monkeypatch):
    clock_reads_warm(monkeypatch, "codex", "opencode")


def opencode_port(rig, tmp_path, request):
    """An OpenCode adapter over a fake hosted session, and how many of its hand-ins
    carry `MARK`."""
    adapter, session = hosted_adapter(
        rig, tmp_path, autoreconnect=True, backoff=itertools.repeat(FAST))
    request.addfinalizer(lambda: session.gone("the test ended"))

    def carried() -> int:
        return sum(MARK in handed.text for handed in session.delivered)

    return adapter, carried


def codex_session(rig, tmp_path, request, **kw):
    """A Codex adapter over a fake hosted session, and the session (`kw` goes to
    `FakeSession`)."""
    session = FakeSession(**kw)
    agent = CodexAgent(qualified="planner@proj-a", name="planner", scope="proj-a",
                       cwd=str(tmp_path), thread_file=codex_threads.path("planner@proj-a"),
                       directors=[])
    adapter = CodexAdapter(agent, find=fake_find(session), autoreconnect=True,
                           backoff=itertools.repeat(FAST), clock=rig.clock)
    request.addfinalizer(lambda: session.gone("the test ended"))
    return adapter, session


def codex_port(rig, tmp_path, request):
    """A Codex adapter over a fake hosted session, and how many hand-ins carry `MARK`."""
    adapter, session = codex_session(rig, tmp_path, request)

    def carried() -> int:
        return sum(MARK in handed.text for handed in session.delivered)

    return adapter, carried


PORTS = {"opencode": opencode_port, "codex": codex_port}


@pytest.fixture(params=list(PORTS))
def port(request, rig, tmp_path):
    adapter, carried = PORTS[request.param](rig, tmp_path, request)
    yield adapter, carried
    adapter.stop()


class InstallHold:
    """Holds a register for `HOLD_S` between the daemon's answer and the install, once
    armed. `holding` is set when the hold starts; with `go` given, the hold first waits
    for it (at most `LIVE_S`). `released_at` is when the held register went on to
    install."""

    def __init__(self, monkeypatch):
        self.armed = threading.Event()
        self.holding = threading.Event()
        self.go: threading.Event | None = None
        self.released_at: float | None = None
        original = binding.register_and_install

        def register_and_install(owner, *, accept=None, **kw):
            inner = accept

            def held_accept(resp):
                if inner is not None:
                    inner(resp)
                if self.armed.is_set():          # read at the answer, not at the call
                    self.armed.clear()
                    self.holding.set()
                    if self.go is not None:
                        self.go.wait(LIVE_S)
                    time.sleep(HOLD_S)
                    self.released_at = time.monotonic()

            return original(owner, accept=held_accept, **kw)

        monkeypatch.setattr(binding, "register_and_install", register_and_install)


@pytest.fixture
def hold(monkeypatch):
    return InstallHold(monkeypatch)


def test_mail_waiting_at_a_reconnect_is_delivered_once_after_the_install(
        rig, port, hold):
    """A bound adapter that cannot take a digest holds one handed message when the
    daemon restarts. The new daemon hands it again at the bind, and the install is held
    a second past the answer. The message is delivered once, after the install."""
    adapter, carried = port
    gate = threading.Event()                          # set: the port may take a digest
    port_can_inject = adapter.can_inject
    adapter.can_inject = lambda: gate.is_set() and port_can_inject()
    delivered_at: list = []
    port_deliver = adapter.deliver

    def deliver(text, high, identity, count):
        if MARK in text:
            delivered_at.append(time.monotonic())
        return port_deliver(text, high, identity, count)

    adapter.deliver = deliver
    adapter.start()
    qualified = adapter.agent.qualified
    assert wait_until(lambda: not adapter.offline and not adapter.replaying, LIVE_S)

    code, out = rig.send(qualified, MARK, sender=dict(name="main", scope="proj-a"))
    assert code == 0, out
    assert wait_until(lambda: adapter.queue, LIVE_S), "the daemon handed the message"

    rig.daemon.stop()
    assert wait_until(lambda: adapter.offline, LIVE_S)
    gate.set()
    hold.armed.set()
    rig.daemon = daemon_mod.Daemon(rig.record, clock=rig.clock,
                                   start_trim_thread=False).start()

    assert wait_until(lambda: carried() >= 1, LIVE_S), \
        "the message waiting at the reconnect was delivered"
    assert hold.released_at is not None, "the install was held past the bind's answer"
    assert delivered_at and delivered_at[0] >= hold.released_at, \
        "delivered on the installed connection, not before it"
    assert not wait_until(lambda: carried() > 1, timeout=0.5), \
        f"delivered once, not {carried()} times"


def test_interrupt_mail_in_a_reconnect_s_gap_is_steered_once_after_the_install(
        rig, tmp_path, request, hold):
    """A Codex adapter mid turn reconnects. Interrupt mail sent after the bind's answer
    and before the install is handed on the new connection, and the install is held until
    the adapter has queued it and a second past that. The message goes into the running
    turn by `steer`, once, after the install."""
    adapter, session = codex_session(rig, tmp_path, request, turn_open=True)
    request.addfinalizer(adapter.stop)
    steered_at: list = []
    session_steer = session.steer

    def steer(text, *, ref=None, **asker):
        if MARK in text:
            steered_at.append(time.monotonic())
        return session_steer(text, ref=ref, **asker)

    session.steer = steer
    queued_at: list = []                    # when the adapter queued the interrupt mail
    on_push = adapter._on_push

    def push(method, params):
        on_push(method, params)
        payload = params.get("payload") or {}
        if (method == "deliver" and MARK in payload.get("text", "")
                and str(payload.get("message_id")) in adapter.held_ids):
            queued_at.append(time.monotonic())

    adapter._on_push = push                 # read by every connect after start

    def carried() -> list:
        return [handed for handed in session.delivered if MARK in handed.text]

    adapter.start()
    qualified = adapter.agent.qualified
    assert wait_until(lambda: not adapter.offline and not adapter.replaying, LIVE_S)
    assert wait_until(lambda: adapter.turn_open, LIVE_S)

    rig.daemon.stop()
    assert wait_until(lambda: adapter.offline, LIVE_S)
    hold.go = threading.Event()
    hold.armed.set()
    rig.daemon = daemon_mod.Daemon(rig.record, clock=rig.clock,
                                   start_trim_thread=False).start()
    assert hold.holding.wait(LIVE_S), "the reconnect reached the bind's answer"
    code, out = rig.send(qualified, MARK, "--interrupt",
                         sender=dict(name="main", scope="proj-a"))
    try:
        assert code == 0, out
        assert wait_until(lambda: queued_at, LIVE_S), "the interrupt mail was queued"
        assert hold.released_at is None, "it was queued while the install was held"
    finally:
        hold.go.set()

    assert wait_until(lambda: carried(), LIVE_S), \
        "the interrupt mail sent in the reconnect's gap was delivered"
    assert all(handed.steer for handed in carried()), "it went into the running turn"
    assert hold.released_at is not None, "the install was held past the bind's answer"
    assert steered_at and steered_at[0] >= hold.released_at, \
        "steered on the installed connection, not before it"
    assert not wait_until(lambda: len(carried()) > 1, timeout=0.5), \
        f"delivered once, not {len(carried())} times"


def test_mail_after_a_reregister_is_delivered_when_the_old_close_lands_late(rig, port):
    """A bound adapter registers again. The close handler of the connection it replaced
    runs on that connection's reader thread, and here it is held until the new
    connection is installed. A close from a replaced connection leaves the installed
    binding online, so mail sent afterwards is delivered."""
    adapter, carried = port
    replaced: list = []                        # the connection the register replaces
    late = threading.Event()                   # set: hold the next close until the install
    ran_late: list = []                        # whether the held close found it installed
    handle_close = adapter._on_daemon_close

    def installed() -> bool:
        daemon = adapter._daemon
        return daemon is not None and daemon is not replaced[0] and not adapter.offline

    def on_daemon_close():
        if late.is_set():
            late.clear()
            ran_late.append(wait_until(installed, LIVE_S))
        handle_close()

    adapter._on_daemon_close = on_daemon_close      # read by every connect after start
    adapter.start()
    qualified = adapter.agent.qualified
    assert wait_until(lambda: not adapter.offline and not adapter.replaying, LIVE_S)

    replaced.append(adapter._daemon)
    late.set()
    reregister(adapter)
    assert wait_until(lambda: ran_late, LIVE_S), "the replaced connection's close ran"
    assert ran_late == [True], "it ran after the new connection was installed"

    code, out = rig.send(qualified, MARK, sender=dict(name="main", scope="proj-a"))
    assert code == 0, out
    assert wait_until(lambda: carried() >= 1, LIVE_S), \
        "mail sent after the late close was delivered"


class DeclineOnce:
    """Declines the next register after its connect, once armed: the connection is
    opened and the bind is never sent. `client` is the connection it declined."""

    def __init__(self, monkeypatch):
        self.armed = threading.Event()
        self.client = None
        original = binding.register_and_install

        def register_and_install(owner, *, register, **kw):
            def declining_register(client):
                if self.armed.is_set():
                    self.armed.clear()
                    self.client = client
                    raise DaemonOffline("comms offline: the test declined this register")
                return register(client)

            return original(owner, register=declining_register, **kw)

        monkeypatch.setattr(binding, "register_and_install", register_and_install)


def test_mail_is_delivered_when_a_declined_register_s_close_lands_after_a_bind(
        rig, port, monkeypatch):
    """A reconnecting adapter's first register is declined after its connect, and the
    close handler of the connection it opened is held until the next register has
    installed. That close leaves the installed binding online, so mail sent afterwards
    is delivered."""
    adapter, carried = port
    decline = DeclineOnce(monkeypatch)
    late = threading.Event()                   # set: hold the next close until the install
    ran_late: list = []                        # whether the held close found it installed
    handle_close = adapter._on_daemon_close

    def installed() -> bool:
        daemon = adapter._daemon
        return (daemon is not None and decline.client is not None
                and daemon is not decline.client and not adapter.offline)

    def on_daemon_close():
        if late.is_set():
            late.clear()
            ran_late.append(wait_until(installed, LIVE_S))
        handle_close()

    adapter._on_daemon_close = on_daemon_close      # read by every connect after start
    adapter.start()
    qualified = adapter.agent.qualified
    assert wait_until(lambda: not adapter.offline and not adapter.replaying, LIVE_S)

    rig.daemon.stop()
    assert wait_until(lambda: adapter.offline, LIVE_S)
    late.set()
    decline.armed.set()
    rig.daemon = daemon_mod.Daemon(rig.record, clock=rig.clock,
                                   start_trim_thread=False).start()
    assert wait_until(lambda: ran_late, LIVE_S), "the declined connection's close ran"
    assert ran_late == [True], "it ran after the next register installed"

    code, out = rig.send(qualified, MARK, sender=dict(name="main", scope="proj-a"))
    assert code == 0, out
    assert wait_until(lambda: carried() >= 1, LIVE_S), \
        "mail sent after the late close was delivered"


class _LockProbe:
    """The claim's register lock, telling `on_skip` when a thread other than `caller`
    tries it without blocking and finds it held: the supervisor skipping its turn."""

    def __init__(self, lock, on_skip):
        self.lock = lock
        self.on_skip = on_skip
        self.caller: threading.Thread | None = None

    def acquire(self, *, blocking=True, timeout=-1):
        got = self.lock.acquire(blocking=blocking, timeout=timeout)
        if not got and not blocking and self.caller is not None \
                and threading.current_thread() is not self.caller:
            self.on_skip()
        return got

    def release(self):
        self.lock.release()

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc_info):
        self.release()


class ReregisterRace:
    """Gives the adapter's supervisor its turn in the middle of a `reregister`, once armed.

    The daemon drops the replaced binding only when it is let go (the test holds its
    handling of the old connection's close), so the reregister's first bind is refused
    while the old close and the refused one's mark the claim offline. Each retry after
    that waits until the supervisor has had its turn: it registered, or it found the
    register lock held and skipped. With `supervisor_first` the old binding is dropped
    as soon as the first bind is refused and the supervisor's register waits for that,
    so a supervisor that registers binds the name; otherwise its register comes while
    the old binding is still held and is refused, and the old binding is dropped after.
    `waited` records, per retry, whether the supervisor's turn came."""

    def __init__(self, rig, adapter, *, supervisor_first: bool):
        self.supervisor_first = supervisor_first
        self.qualified = adapter.agent.qualified
        self.caller: threading.Thread | None = None
        self.tries = 0
        self.waited: list = []
        self.let_go = threading.Event()        # the daemon may drop the old binding
        self.dropped = threading.Event()       # it did
        self.turn_over = threading.Event()     # the supervisor registered or skipped
        self._holding = False

        daemon = rig.daemon
        on_closed = daemon.host._on_closed     # `Daemon._deregister`, bound at its start

        def held_close(conn):
            held = any(b.conn is conn and b.qualified == self.qualified
                       for b in list(daemon.bindings.values()))
            if held and self._holding:
                self._holding = False
                self.let_go.wait(LIVE_S)
                on_closed(conn)
                self.dropped.set()
                return
            on_closed(conn)

        daemon.host._on_closed = held_close

        self.probe = _LockProbe(adapter.claims.register_lock, self.turn_over.set)
        adapter.claims.register_lock = self.probe
        connect = adapter.connect_daemon

        def connect_daemon():
            if self.caller is None:
                return connect()
            if threading.current_thread() is not self.caller:
                if self.supervisor_first:
                    self.dropped.wait(LIVE_S)
                try:
                    return connect()
                finally:
                    self.turn_over.set()
            self.tries += 1
            if self.tries > 1:
                self.waited.append(self.turn_over.wait(LIVE_S))
                self.let_go.set()
            try:
                return connect()
            except DaemonError:
                if self.tries == 1 and self.supervisor_first:
                    self.let_go.set()
                raise

        adapter.connect_daemon = connect_daemon

    def arm(self) -> None:
        """From now on the calling thread's registers are the reregister's."""
        self._holding = True
        self.caller = self.probe.caller = threading.current_thread()


@pytest.mark.parametrize("supervisor_first", [True, False],
                         ids=["supervisor-binds", "supervisor-refused"])
def test_a_reregister_keeps_the_name_and_its_mail_when_the_supervisor_tries_meanwhile(
        rig, port, supervisor_first):
    """The daemon drops the binding a reregister replaces late, so the claim is offline
    while the reregister retries its refused bind, and the adapter's supervisor gets its
    turn in that gap. The reregister holds the register lock, so the supervisor skips:
    it neither binds first, which would leave the reregister refused as already bound,
    nor is refused by the old binding, which would put the claim in standby under the
    reregister's binding and drop its mail. The reregister binds, the claim is held, and
    mail sent afterwards is delivered."""
    adapter, carried = port
    race = ReregisterRace(rig, adapter, supervisor_first=supervisor_first)
    adapter.start()
    qualified = adapter.agent.qualified
    assert wait_until(lambda: not adapter.offline and not adapter.replaying, LIVE_S)

    race.arm()
    try:
        reregister(adapter)
    except DaemonError as exc:
        pytest.fail(f"the reregister was refused: {exc}")
    assert race.tries > 1, "the reregister's first bind was refused"
    assert race.waited and all(race.waited), "the supervisor had its turn meanwhile"
    assert race.dropped.is_set(), "the daemon dropped the replaced binding"
    assert adapter.claims.state == claimfile.BOUND and adapter.claims.holds, \
        f"the claim is held, not {adapter.claims.state} (lost: {adapter.claims.lost})"
    assert not adapter.offline

    code, out = rig.send(qualified, MARK, sender=dict(name="main", scope="proj-a"))
    assert code == 0, out
    assert wait_until(lambda: carried() >= 1, LIVE_S), \
        "mail sent after the reregister was delivered"


# ------------------------------------------------------------------ in hand over a restart
#
# A message handed to a session belongs to the session's launch, not to its connection.
# When the daemon restarts inside the message's turn, the new binding hands the row again,
# and the adapter, which still has it in hand, takes the row into a digest of the new
# binding (`open_digest`) and acks it when its turn ends with an answer. It is not passed
# on again.

def _restart(rig):
    rig.daemon.stop()
    rig.daemon = daemon_mod.Daemon(rig.record, clock=rig.clock,
                                   start_trim_thread=False).start()
    return rig.daemon


class TurnPort:
    """A port over a fake hosted session whose turns the test ends by hand."""

    def __init__(self, adapter, session, remake=None):
        self.adapter = adapter
        self.session = session
        self.qualified = adapter.agent.qualified
        #: `remake(rig, tmp_path, request)`: another (adapter, session) for the name.
        self.remake = remake

    def carried(self, mark=MARK) -> int:
        return sum(mark in handed.text for handed in self.session.delivered)

    def send(self, rig, text=MARK, *flags) -> str:
        """Send `text` to the port's name and wait for its hand-over: its message id."""
        before = set(self.adapter.held_ids)
        code, out = rig.send(self.qualified, text, *flags,
                             sender=dict(name="main", scope="proj-a"))
        assert code == 0, out
        return wait_until(lambda: next(iter(set(self.adapter.held_ids) - before), None),
                          LIVE_S)

    def bound(self, rig) -> bool:
        return (self.qualified in rig.daemon.bindings and not self.adapter.offline
                and not self.adapter.replaying)

    def handed_again(self, rig, mid) -> bool:
        """The new binding handed `mid`."""
        b = rig.daemon.bindings.get(self.qualified)
        return b is not None and mid in b.delivered


def _opencode_turns(rig, tmp_path, request):
    adapter, session = hosted_adapter(
        rig, tmp_path, autoreconnect=True, backoff=itertools.repeat(FAST))
    request.addfinalizer(lambda: session.gone("the test ended"))
    return adapter, session


TURN_PORTS = {"opencode": _opencode_turns, "codex": codex_session}


@pytest.fixture(params=list(TURN_PORTS))
def turns(request, rig, tmp_path):
    make = TURN_PORTS[request.param]
    adapter, session = make(rig, tmp_path, request)
    yield TurnPort(adapter, session, make)
    adapter.stop()


def _rows(rig, qualified) -> set:
    with rig.daemon._lock:
        return set(rig.daemon.queue.get(qualified, {}))


def test_a_restart_inside_a_turn_puts_the_message_in_once_and_acks_it(rig, turns):
    """A message is in a running turn when the daemon stops and starts. The new binding
    hands its row again; the session gets it once, and after the turn's answer the row
    is gone and the cursor has moved to it."""
    from conftest import cursor_of

    adapter, session = turns.adapter, turns.session
    adapter.start()
    assert wait_until(lambda: turns.bound(rig), LIVE_S)
    mid = turns.send(rig)
    assert wait_until(lambda: turns.carried() == 1 and session.open_turn, LIVE_S)

    _restart(rig)
    assert wait_until(lambda: turns.bound(rig), LIVE_S), "the adapter bound again"
    assert wait_until(lambda: turns.handed_again(rig, mid), LIVE_S), \
        "the new binding handed the row again"
    session.end_turn("answer")
    assert wait_until(lambda: not _rows(rig, turns.qualified) or turns.carried() > 1,
                      LIVE_S)
    assert turns.carried() == 1, f"put in {turns.carried()} times"
    assert not wait_until(lambda: turns.carried() > 1, timeout=0.5)
    assert _rows(rig, turns.qualified) == set(), "the row is gone"
    assert wait_until(lambda: cursor_of(turns.qualified) == mid, LIVE_S), \
        "the cursor moved to the message"


class Rule:
    """One step `CallGate` takes into a picked call: `refuse` it, or `hold` it until
    `go` (before asking with `before`, else after the daemon answered). `at` is set when
    a picked call reaches the step; `calls` holds when each one did."""

    def __init__(self, method, when, *, refuse: bool, before: bool, times: int):
        self.method = method
        self.when = when
        self.refuse = refuse
        self.before = before
        self.times = times
        self.at = threading.Event()
        self.go = threading.Event()
        self.calls: list[float] = []


class CallGate:
    """Steps into `DaemonClient.call` for the calls a rule picks (`when(client,
    params)`), each rule `times` times. Everything else goes through untouched."""

    def __init__(self, monkeypatch):
        from moxi_comms import client as client_mod

        self.rules: list[Rule] = []
        self._lock = threading.Lock()
        original = client_mod.DaemonClient.call
        gate = self

        def call(client, method, params=None, **kw):
            rule = gate._pick(client, method, params or {})
            if rule is None:
                return original(client, method, params, **kw)
            rule.calls.append(time.monotonic())
            if rule.refuse:
                rule.at.set()
                raise DaemonError(f"{method} refused by the test")
            if rule.before:
                rule.at.set()
                rule.go.wait(LIVE_S)
                return original(client, method, params, **kw)
            answer = original(client, method, params, **kw)
            rule.at.set()
            rule.go.wait(LIVE_S)
            return answer

        monkeypatch.setattr(client_mod.DaemonClient, "call", call)

    def _pick(self, client, method, params):
        with self._lock:
            for rule in self.rules:
                if rule.method == method and rule.times > 0 and rule.when(client, params):
                    rule.times -= 1
                    return rule
        return None

    def refuse(self, method, when, *, times=1) -> Rule:
        rule = Rule(method, when, refuse=True, before=False, times=times)
        self.rules.append(rule)
        return rule

    def hold(self, method, when, *, before=False) -> Rule:
        rule = Rule(method, when, refuse=False, before=before, times=1)
        self.rules.append(rule)
        return rule


@pytest.fixture
def gate(monkeypatch):
    return CallGate(monkeypatch)


def _copy_of(adapter, mid):
    """Picks the `open_digest` that reopens the copy of `mid`."""
    return lambda client, params: (params.get("ids") == [mid]
                                   and mid in adapter.in_hand.copies)


def _naming(rig, turns, mid):
    """Picks the `turn_ended` whose digests hold `mid` on the daemon now running."""
    def when(client, params):
        named = [*(params.get("handled") or ()), *(params.get("unhandled") or ())]
        for digest in named:
            try:
                found = rig.daemon.books.digest(digest)
            except Exception:                                      # noqa: BLE001
                found = None
            if found is not None and mid in found["ids"]:
                return True
        return False
    return when


def _reopened(turns, mid) -> bool:
    adapter = turns.adapter
    return mid in adapter.in_hand.digest and mid not in adapter.in_hand.copies


def _undelivered(rig, qualified) -> bool:
    return rig.daemon._owed_query({"identity": qualified, "authors": {},
                                   "referents": []})["undelivered"]


def _in_turn(rig, turns, text=MARK) -> str:
    """Bind, and hand `text` into a turn that runs: its message id."""
    turns.adapter.start()
    assert wait_until(lambda: turns.bound(rig), LIVE_S)
    mid = turns.send(rig, text)
    assert wait_until(lambda: turns.carried(text) == 1 and turns.session.open_turn,
                      LIVE_S)
    return mid


def _acked(rig, turns, mid) -> bool:
    from conftest import cursor_of
    return (mid not in _rows(rig, turns.qualified)
            and int(cursor_of(turns.qualified) or 0) >= int(mid))


def _once(rig, turns, mid, text=MARK) -> None:
    """The message's row is acked and it went into the session exactly once."""
    assert wait_until(lambda: _acked(rig, turns, mid) or turns.carried(text) > 1, LIVE_S)
    assert turns.carried(text) == 1, f"put in {turns.carried(text)} times"
    assert not wait_until(lambda: turns.carried(text) > 1, timeout=0.5)
    assert _acked(rig, turns, mid), "the row is acked"


def test_a_turn_answered_while_the_daemon_is_down_is_acked_after_the_bind(rig, turns):
    """The turn ends with an answer while the daemon is down. The message is answered
    in the launch: when the new binding hands it, it is acked and not passed on."""
    mid = _in_turn(rig, turns)
    rig.daemon.stop()
    assert wait_until(lambda: turns.adapter.offline, LIVE_S)
    turns.session.end_turn("answer")
    assert wait_until(lambda: mid in turns.adapter.in_hand.answered, LIVE_S)
    rig.daemon = daemon_mod.Daemon(rig.record, clock=rig.clock,
                                   start_trim_thread=False).start()
    assert wait_until(lambda: turns.handed_again(rig, mid), LIVE_S)
    _once(rig, turns, mid)
    assert mid not in turns.adapter.in_hand.answered


@pytest.mark.parametrize("outcome", ["interrupted", "failed"])
def test_a_turn_that_fails_while_the_daemon_is_down_puts_it_in_again(rig, turns, outcome):
    """The turn ends without an answer while the daemon is down: nobody can say the
    message was read, so the new binding's hand-over goes in again."""
    mid = _in_turn(rig, turns)
    rig.daemon.stop()
    assert wait_until(lambda: turns.adapter.offline, LIVE_S)
    turns.session.end_turn(outcome)
    rig.daemon = daemon_mod.Daemon(rig.record, clock=rig.clock,
                                   start_trim_thread=False).start()
    assert wait_until(lambda: turns.carried() == 2, LIVE_S), "it went in again"
    assert mid in _rows(rig, turns.qualified)


def test_two_restarts_inside_one_turn_put_it_in_once_and_ack_it(rig, turns):
    """Each bind clears the copy and its digest, never what is in hand: the third
    daemon's copy is reopened, and the turn's answer acks it."""
    mid = _in_turn(rig, turns)
    for _ in range(2):
        _restart(rig)
        assert wait_until(lambda: turns.bound(rig) and turns.handed_again(rig, mid),
                          LIVE_S)
        assert wait_until(lambda: _reopened(turns, mid), LIVE_S)
    turns.session.end_turn("answer")
    _once(rig, turns, mid)


def test_a_digest_of_several_one_of_them_held_is_acked_whole_and_none_repeats(
        rig, turns):
    """Two messages in one digest, one sent `--held`. After a restart the plain one is
    handed at the bind and reopened; the held one is handed at the turn's end, when it
    is answered already, and acked there. Neither goes in again, and both are acked."""
    adapter, session = turns.adapter, turns.session
    gate_open = threading.Event()
    can_inject = adapter.can_inject
    adapter.can_inject = lambda: gate_open.is_set() and can_inject()
    adapter.start()
    assert wait_until(lambda: turns.bound(rig), LIVE_S)
    plain = turns.send(rig, "PLAIN-ONE")
    _held_waiting(rig, turns, "HELD-ONE")
    session.start_turn()                   # the person's turn: its end releases held mail
    assert wait_until(lambda: adapter.turn_open, LIVE_S)
    session.end_turn("answer")
    assert wait_until(lambda: len(adapter.held_ids) == 2, LIVE_S)
    held = next(m for m in adapter.held_ids if m != plain)
    gate_open.set()
    assert wait_until(lambda: turns.carried("PLAIN-ONE") == 1 and session.open_turn,
                      LIVE_S)
    assert turns.carried("HELD-ONE") == 1, "both went in one digest"

    _restart(rig)
    assert wait_until(lambda: turns.bound(rig) and _reopened(turns, plain), LIVE_S)
    assert not turns.handed_again(rig, held), "the held one waits for a release"
    session.end_turn("answer")
    assert wait_until(lambda: turns.handed_again(rig, held), LIVE_S), \
        "the turn's end released the held one"
    _once(rig, turns, held, "HELD-ONE")
    _once(rig, turns, plain, "PLAIN-ONE")


def test_a_launch_that_ends_with_it_in_hand_leaves_it_to_the_next_session(
        rig, turns, tmp_path, request):
    """After a restart the message is reopened, and the launch ends with its turn still
    running: the binding's end puts the row back, and the name's next session gets it."""
    mid = _in_turn(rig, turns)
    _restart(rig)
    assert wait_until(lambda: turns.bound(rig) and _reopened(turns, mid), LIVE_S)
    turns.adapter.stop()
    assert wait_until(lambda: turns.qualified not in rig.daemon.bindings, LIVE_S)
    assert mid in _rows(rig, turns.qualified)
    again = TurnPort(*turns.remake(rig, tmp_path, request))
    request.addfinalizer(again.adapter.stop)
    again.adapter.start()
    assert wait_until(lambda: again.carried() == 1, LIVE_S), "the next session got it"


@pytest.mark.parametrize("outcome", ["interrupted", "failed"])
def test_a_turn_that_fails_after_the_reopening_puts_it_in_again(rig, turns, outcome):
    """The copy is reopened and its turn then fails: the reopened digest is reported
    unhandled, and the row goes in again at the next release point after the daemon's
    back-off, as any unanswered turn's does."""
    mid = _in_turn(rig, turns)
    _restart(rig)
    assert wait_until(lambda: turns.bound(rig) and _reopened(turns, mid), LIVE_S)
    turns.session.end_turn(outcome)
    assert wait_until(lambda: mid in _rows(rig, turns.qualified)
                      and not turns.handed_again(rig, mid), LIVE_S), "its row waits"
    _release_point(rig, turns)
    assert wait_until(lambda: turns.carried() == 2, LIVE_S), "it went in again"


def _release_point(rig, turns) -> None:
    """Past the daemon's back-off for an unanswered hand, the person's own turn ends:
    a release point."""
    rig.clock.advance(daemon_mod.UNHANDLED_BACKOFF_START_S + 1)
    turns.session.start_turn()
    assert wait_until(lambda: turns.adapter.turn_open, LIVE_S)
    turns.session.end_turn("answer")


@pytest.mark.parametrize("outcome", ["answer", "interrupted"])
def test_a_turn_that_ends_while_its_copy_is_reopened_is_read_where_it_lands(
        rig, turns, gate, outcome):
    """The turn ends while `open_digest` for its copy is under way. Answered, the new
    digest is acked at once and nothing goes in again; not answered, it goes in as new
    mail."""
    mid = _in_turn(rig, turns)
    held = gate.hold("open_digest", _copy_of(turns.adapter, mid))
    _restart(rig)
    assert held.at.wait(LIVE_S), "the copy's open_digest was answered"
    turns.session.end_turn(outcome)
    assert wait_until(lambda: mid not in turns.adapter.in_hand.held, LIVE_S)
    held.go.set()
    if outcome == "answer":
        _once(rig, turns, mid)
    else:
        assert wait_until(lambda: turns.carried() == 2, LIVE_S), "it went in again"


def test_a_hand_in_that_raises_then_a_bind_puts_it_in(rig, turns):
    """The port's hand-in raises: the message leaves the launch's hand. The restart's
    bind hands it, and it goes in as new mail."""
    adapter = turns.adapter
    deliver = adapter.deliver
    raised: list = []

    def failing(text, high, identity, count, **kw):
        if MARK in text and not raised:
            raised.append(high)
            raise RuntimeError("the hand-in broke")
        return deliver(text, high, identity, count, **kw)

    adapter.deliver = failing
    adapter.start()
    assert wait_until(lambda: turns.bound(rig), LIVE_S)
    code, out = rig.send(turns.qualified, MARK, sender=dict(name="main", scope="proj-a"))
    assert code == 0, out
    assert wait_until(lambda: raised, LIVE_S)
    assert wait_until(lambda: not adapter.in_hand.held, LIVE_S)
    _restart(rig)
    assert wait_until(lambda: turns.carried() == 1, LIVE_S), "it went in"


class BrokenHandIn:
    """Steps into the adapter's report of a hand-in that broke (`report_turn_end`
    marked `hand_in_failed`) for `mid`. With `until` given, the report first waits for
    it (at most `LIVE_S`), and `waited` is what it read then. `done` is set once the
    report is sent."""

    def __init__(self, monkeypatch, adapter, mid, until=None):
        self.done = threading.Event()
        self.waited: bool | None = None
        report = adapter.report_turn_end

        def report_turn_end(handled=(), unhandled=(), *, hand_in_failed=False):
            ours = hand_in_failed and mid in {str(m) for m in unhandled}
            if ours and until is not None and self.waited is None:
                self.waited = bool(wait_until(until, LIVE_S))
            report(handled, unhandled, hand_in_failed=hand_in_failed)
            if ours:
                self.done.set()

        monkeypatch.setattr(adapter, "report_turn_end", report_turn_end)


def _reopen_after(monkeypatch, adapter, mid, report: BrokenHandIn) -> list:
    """Hold the adapter's `reopen` while the copy of `mid` is in hand, until `report`
    is sent (at most `LIVE_S`). The list it returns gets, at each `reopen` that finds
    the copy, whether the report was sent by then."""
    reopen = adapter.reopen
    seen: list[bool] = []

    def held_reopen():
        if mid in adapter.in_hand.copies:
            seen.append(report.done.wait(LIVE_S))
        reopen()

    monkeypatch.setattr(adapter, "reopen", held_reopen)
    return seen


def _wake_backoff(rig) -> None:
    """Have the daemon's back-off releases read the rig's clock now: they read it at
    each wake, and moving the clock wakes nothing."""
    with rig.daemon._backoff_cond:
        rig.daemon._backoff_cond.notify_all()


@pytest.mark.parametrize("order", [None, "report-first", "reopen-first"],
                         ids=["hand-over", "raises-report-first", "raises-reopen-first"])
def test_a_bind_between_the_digest_and_the_hand_over(rig, turns, monkeypatch, order):
    """The digest is opened and the hand-over waits; the daemon restarts, and the new
    binding's hand-over of the row comes in that gap, as a copy. Handed over, the
    message goes in once and is acked.

    The hand-over can raise instead. Then two threads go at once: one reports the
    broken hand-in to the daemon, and the flush loop's `reopen` settles the copy. Each
    order is forced as a case of its own, for both ports.

    The report first: the message is no longer held when `reopen` reads the copy, so
    the copy goes in at once as new mail, once, and its answer acks it.

    `reopen` first: the message still reads held, so `reopen` takes the copy into a
    digest of the new binding, and the report then names that digest unhandled. A hand-in
    that broke releases no mail, its own row included: the text may have gone in
    already, and handing it again at once could repeat it without end. So the row waits
    on the daemon's books, past the back-off too, and nothing goes into the session. The
    next release point brings it in: the person's own turn ends, and the message goes in
    once and is acked."""
    adapter, session = turns.adapter, turns.session
    go = threading.Event()
    waiting = threading.Event()
    session_deliver = session.deliver

    def deliver(text, **kw):
        if MARK in text and not waiting.is_set():
            waiting.set()
            go.wait(LIVE_S)
            if order is not None:
                raise RuntimeError("the hand-over broke")
        return session_deliver(text, **kw)

    session.deliver = deliver
    adapter.start()
    assert wait_until(lambda: turns.bound(rig), LIVE_S)
    mid = turns.send(rig)
    assert waiting.wait(LIVE_S)
    assert mid in adapter.in_hand.held
    if order == "report-first":
        report = BrokenHandIn(monkeypatch, adapter, mid)
        seen = _reopen_after(monkeypatch, adapter, mid, report)
    elif order == "reopen-first":
        report = BrokenHandIn(monkeypatch, adapter, mid,
                              until=lambda: _reopened(turns, mid))
    _restart(rig)
    assert wait_until(lambda: turns.bound(rig) and mid in adapter.in_hand.copies, LIVE_S)
    go.set()
    if order is None:
        assert wait_until(lambda: session.open_turn and _reopened(turns, mid), LIVE_S)
        session.end_turn("answer")
        _once(rig, turns, mid)
        return
    assert report.done.wait(LIVE_S), "the broken hand-in was reported"
    if order == "report-first":
        assert wait_until(lambda: turns.carried() == 1, LIVE_S), "it went in as new mail"
        assert seen and all(seen), "the report was sent before reopen read the copy"
        assert wait_until(lambda: session.open_turn, LIVE_S)
        session.end_turn("answer")
        _once(rig, turns, mid)
        return
    assert report.waited, "reopen settled the copy before the report was sent"
    assert wait_until(lambda: mid in _rows(rig, turns.qualified)
                      and not turns.handed_again(rig, mid), LIVE_S), \
        "the daemon put its row back to waiting"
    assert mid not in adapter.in_hand.copies and mid not in adapter.held_ids, \
        "the launch has nothing of it left to put in"
    rig.clock.advance(daemon_mod.UNHANDLED_BACKOFF_START_S + 1)
    _wake_backoff(rig)
    assert not wait_until(lambda: turns.carried() or turns.handed_again(rig, mid),
                          timeout=0.5), "it waits for a release point"
    assert mid in _rows(rig, turns.qualified), "its row is still on the daemon's books"
    _release_point(rig, turns)
    assert wait_until(lambda: turns.carried() == 1, LIVE_S), "the turn's end put it in"
    assert wait_until(lambda: session.open_turn, LIVE_S)
    session.end_turn("answer")
    _once(rig, turns, mid)


@pytest.mark.parametrize("asked", ["old-connection", "after-the-install"])
def test_a_batch_taken_before_a_bind_is_dropped_and_the_new_hand_over_goes_once(
        rig, turns, asked):
    """A batch leaves the queue, and a bind comes before its `open_digest` is answered:
    asked on the closed connection, or asked only after the new one is installed. The
    bind count read when the batch left the queue drops it either way, and the row the
    new binding handed in the gap goes in, once."""
    adapter = turns.adapter
    go = threading.Event()
    reached = threading.Event()
    open_digest = adapter.open_digest
    armed = [True]

    def held_open(ids):
        if armed[0]:
            armed[0] = False
            reached.set()
            if asked == "old-connection":
                client = adapter._daemon
                go.wait(LIVE_S)
                if client is None or not client.connected:
                    raise DaemonOffline("comms offline: the test's connection closed")
                return client.call("open_digest", {"ids": list(ids)})
            go.wait(LIVE_S)
        return open_digest(ids)

    adapter.open_digest = held_open
    adapter.start()
    assert wait_until(lambda: turns.bound(rig), LIVE_S)
    code, out = rig.send(turns.qualified, MARK, sender=dict(name="main", scope="proj-a"))
    assert code == 0, out
    assert reached.wait(LIVE_S)
    _restart(rig)
    assert wait_until(lambda: turns.bound(rig) and adapter.queue, LIVE_S), \
        "the new binding handed the row as new mail"
    go.set()
    assert wait_until(lambda: turns.carried() == 1 and turns.session.open_turn, LIVE_S)
    assert not wait_until(lambda: turns.carried() > 1, timeout=1.0), "once"
    turns.session.end_turn("answer")
    assert wait_until(lambda: not _rows(rig, turns.qualified), LIVE_S), "acked"


# ------------------------------------------------------------------ the gap at a reconnect
#
# The daemon has answered the bind and handed the rows; the adapter has not installed the
# new connection, so it is still offline. The message is in hand, and its copy comes in
# that gap. Each order of what follows is held here with the install held (`InstallHold`
# with its `go`).

def _gap(rig, turns, hold, mid):
    """Restart with the install held, until the copy of `mid` has come in the gap."""
    hold.go = threading.Event()
    hold.armed.set()
    _restart(rig)
    assert hold.holding.wait(LIVE_S), "the bind was answered"
    assert wait_until(lambda: mid in turns.adapter.in_hand.copies, LIVE_S), \
        "the copy came in the gap"
    assert turns.adapter.offline


@pytest.mark.parametrize("when", ["after-the-install", "in-the-gap"])
@pytest.mark.parametrize("outcome", ["answer", "interrupted"])
def test_a_copy_in_the_gap_settles_by_its_turn(rig, turns, hold, when, outcome):
    """The copy comes in the gap. The turn answered, after the install or in the gap,
    the message goes in once and is acked; interrupted, it goes in again."""
    mid = _in_turn(rig, turns)
    _gap(rig, turns, hold, mid)
    if when == "in-the-gap":
        turns.session.end_turn(outcome)
        assert wait_until(lambda: mid not in turns.adapter.in_hand.held, LIVE_S)
    hold.go.set()
    assert wait_until(lambda: turns.bound(rig), LIVE_S)
    if when == "after-the-install":
        assert wait_until(lambda: _reopened(turns, mid), LIVE_S)
        turns.session.end_turn(outcome)
    if outcome == "answer":
        _once(rig, turns, mid)
    elif when == "in-the-gap":
        assert wait_until(lambda: turns.carried() == 2, LIVE_S), "it went in again"
    else:
        assert wait_until(lambda: mid in _rows(rig, turns.qualified)
                          and not turns.handed_again(rig, mid), LIVE_S)
        _release_point(rig, turns)
        assert wait_until(lambda: turns.carried() == 2, LIVE_S), "it went in again"


class GapClose:
    """Keeps the connection of the next register once armed, so the test can close it in
    the gap: `client`."""

    def __init__(self, monkeypatch):
        self.armed = threading.Event()
        self.client = None
        original = binding.register_and_install

        def register_and_install(owner, *, register, **kw):
            def keeping(client):
                if self.armed.is_set():
                    self.armed.clear()
                    self.client = client
                return register(client)

            return original(owner, register=keeping, **kw)

        monkeypatch.setattr(binding, "register_and_install", register_and_install)


@pytest.mark.parametrize("second", ["restart", "connection-closes"])
@pytest.mark.parametrize("outcome", ["answer", "interrupted"])
def test_a_second_bind_in_the_gap_clears_the_copy_not_what_is_in_hand(
        rig, turns, hold, monkeypatch, second, outcome):
    """The copy comes in the gap, and before the install the daemon restarts again, or
    the new connection closes. The adapter stays offline and binds again; that bind
    clears the copy, not what is in hand, and the next binding hands the row again. The
    turn answered, the message goes in once and is acked; interrupted, again."""
    closer = GapClose(monkeypatch)
    mid = _in_turn(rig, turns)
    closer.armed.set()
    _gap(rig, turns, hold, mid)
    first = rig.daemon
    if second == "restart":
        _restart(rig)
    else:
        closer.client.close()
    hold.go.set()
    assert wait_until(lambda: turns.bound(rig) and rig.daemon.bindings[
        turns.qualified].conn is not None, LIVE_S)
    if second == "connection-closes":
        assert rig.daemon is first
    assert wait_until(lambda: _reopened(turns, mid), LIVE_S), "reopened after the bind"
    turns.session.end_turn(outcome)
    if outcome == "answer":
        _once(rig, turns, mid)
    else:
        _release_point_when_waiting(rig, turns, mid)
        assert wait_until(lambda: turns.carried() == 2, LIVE_S), "it went in again"


def _release_point_when_waiting(rig, turns, mid) -> None:
    assert wait_until(lambda: mid in _rows(rig, turns.qualified)
                      and not turns.handed_again(rig, mid), LIVE_S)
    _release_point(rig, turns)


@pytest.mark.parametrize("method", ["open_digest", "turn_ended"])
@pytest.mark.parametrize("outcome", ["answer", "interrupted"])
def test_a_restart_while_a_step_is_under_way_does_not_count_its_answer(
        rig, turns, gate, method, outcome):
    """A second restart comes while the copy's `open_digest` or the turn's `turn_ended`
    is under way. Its answer doesn't count; the next binding hands the row again, and
    the message goes in once and is acked when its turn is answered, again when not."""
    adapter, session = turns.adapter, turns.session
    mid = _in_turn(rig, turns)
    if method == "open_digest":
        held = gate.hold("open_digest", _copy_of(adapter, mid))
        _restart(rig)
        assert held.at.wait(LIVE_S)
        _restart(rig)
        held.go.set()
        assert wait_until(lambda: turns.bound(rig) and _reopened(turns, mid), LIVE_S)
        session.end_turn(outcome)
    else:
        _restart(rig)
        assert wait_until(lambda: turns.bound(rig) and _reopened(turns, mid), LIVE_S)
        held = gate.hold("turn_ended", _naming(rig, turns, mid), before=True)
        session.end_turn(outcome)
        assert held.at.wait(LIVE_S)
        _restart(rig)
        held.go.set()
        assert wait_until(lambda: turns.bound(rig), LIVE_S)
    if outcome == "answer":
        assert wait_until(lambda: turns.handed_again(rig, mid), LIVE_S)
        _once(rig, turns, mid)
        return
    if method == "open_digest":
        _release_point_when_waiting(rig, turns, mid)
    assert wait_until(lambda: turns.carried() == 2, LIVE_S), "it went in again"


def test_a_copy_in_the_gap_and_a_launch_that_ends_leave_it_to_the_next_session(
        rig, turns, hold, tmp_path, request):
    """The copy comes in the gap, and the launch ends before the install: nothing is
    bound, the row waits, and the name's next session gets it."""
    mid = _in_turn(rig, turns)
    _gap(rig, turns, hold, mid)
    turns.adapter.stop()
    hold.go.set()
    assert wait_until(lambda: turns.qualified not in rig.daemon.bindings
                      and mid in _rows(rig, turns.qualified), LIVE_S)
    again = TurnPort(*turns.remake(rig, tmp_path, request))
    request.addfinalizer(again.adapter.stop)
    again.adapter.start()
    assert wait_until(lambda: again.carried() == 1, LIVE_S), "the next session got it"


@pytest.mark.parametrize("released_by", ["turn-end", "compaction"])
def test_a_held_row_handed_after_the_install_is_reopened_or_acked(
        rig, turns, released_by):
    """A message sent `--held` is in a turn when the daemon restarts; the new binding
    hands it only at a later release point, when the adapter is online. Handed while
    its turn runs (a compaction), it is reopened and acked at the turn's end; handed at
    the turn's end, it is answered and acked there. It goes in once."""
    adapter, session = turns.adapter, turns.session
    adapter.start()
    assert wait_until(lambda: turns.bound(rig), LIVE_S)
    _held_waiting(rig, turns, MARK)
    session.start_turn()
    assert wait_until(lambda: adapter.turn_open, LIVE_S)
    session.end_turn("answer")             # a release point: the held row is handed
    assert wait_until(lambda: turns.carried() == 1 and session.open_turn, LIVE_S)
    (mid,) = adapter.in_hand.held
    _restart(rig)
    assert wait_until(lambda: turns.bound(rig), LIVE_S)
    assert not wait_until(lambda: turns.handed_again(rig, mid), timeout=0.5), \
        "the held row waits for a release point"
    if released_by == "compaction":
        session.ready("compact")
        assert wait_until(lambda: _reopened(turns, mid), LIVE_S)
    session.end_turn("answer")
    _once(rig, turns, mid)


# ------------------------------------------------------------------ refused and repeated

def test_a_refused_reopening_is_tried_again_after_the_wait(rig, turns, gate):
    """The daemon refuses the copy's `open_digest`: the copy is kept, and tried again
    after `FLUSH_RETRY`, no sooner."""
    from moxi_comms.adapters.harness import FLUSH_RETRY

    mid = _in_turn(rig, turns)
    refused = gate.refuse("open_digest", _copy_of(turns.adapter, mid))
    tried = gate.hold("open_digest", _copy_of(turns.adapter, mid))
    tried.go.set()
    _restart(rig)
    assert refused.at.wait(LIVE_S)
    assert wait_until(lambda: _reopened(turns, mid), LIVE_S)
    assert tried.calls[0] - refused.calls[0] >= FLUSH_RETRY * 0.9
    turns.session.end_turn("answer")
    _once(rig, turns, mid)


def test_a_refused_turn_end_is_sent_again_after_the_wait_and_acks(rig, turns, gate):
    """The daemon refuses the `turn_ended` that acks the reopened digest while the
    connection stays: it is owed, sent again after the wait, and acks the message."""
    from moxi_comms.adapters.harness import FLUSH_RETRY

    mid = _in_turn(rig, turns)
    _restart(rig)
    assert wait_until(lambda: turns.bound(rig) and _reopened(turns, mid), LIVE_S)
    refused = gate.refuse("turn_ended", _naming(rig, turns, mid))
    again = gate.hold("turn_ended", _naming(rig, turns, mid))
    again.go.set()
    turns.session.end_turn("answer")
    assert refused.at.wait(LIVE_S)
    _once(rig, turns, mid)
    assert again.calls and again.calls[0] - refused.calls[0] >= FLUSH_RETRY * 0.9


def _held_waiting(rig, turns, text="HELD-WAITING") -> str:
    """A `--held` message to the bound name, once the daemon has its row: it waits for a
    release point. The send returns before that, and a turn end the daemon reads first
    releases nothing of it."""
    code, out = rig.send(turns.qualified, text, "--held",
                         sender=dict(name="main", scope="proj-a"))
    assert code == 0, out
    assert wait_until(lambda: _rows(rig, turns.qualified), LIVE_S)
    return max(_rows(rig, turns.qualified), key=int)


def test_a_late_ack_releases_no_waiting_mail(rig, turns):
    """The turn was answered while the daemon was down; after the bind its copy is acked
    by a settle-only `turn_ended`, which is no release point: a held message waits on,
    until the session's next turn ends."""
    mid = _in_turn(rig, turns)
    rig.daemon.stop()
    assert wait_until(lambda: turns.adapter.offline, LIVE_S)
    turns.session.end_turn("answer")
    rig.daemon = daemon_mod.Daemon(rig.record, clock=rig.clock,
                                   start_trim_thread=False).start()
    assert wait_until(lambda: turns.bound(rig) and _acked(rig, turns, mid), LIVE_S)
    waiting = _held_waiting(rig, turns)
    assert not wait_until(lambda: turns.handed_again(rig, waiting), timeout=0.5)
    turns.session.start_turn()
    turns.session.end_turn("answer")
    assert wait_until(lambda: turns.carried("HELD-WAITING") == 1, LIVE_S), \
        "the next real turn end released it"


@pytest.mark.parametrize("report", ["turn-end", "failed-hand-in"])
def test_a_turn_end_sent_again_keeps_its_marks(rig, turns, gate, report):
    """A refused `turn_ended` is sent again with its own marks: a real turn end's
    repeat is still a release point, and a failed hand-in's still releases nothing."""
    adapter, session = turns.adapter, turns.session
    mid = _in_turn(rig, turns)
    waiting = _held_waiting(rig, turns)
    refused = gate.refuse("turn_ended", _naming(rig, turns, mid))
    again = gate.hold("turn_ended", _naming(rig, turns, mid))
    again.go.set()
    if report == "turn-end":
        session.end_turn("answer")
    else:
        adapter.report_turn_end(unhandled=[mid], hand_in_failed=True)
    assert refused.at.wait(LIVE_S)
    assert wait_until(lambda: again.calls, LIVE_S), "sent again"
    if report == "turn-end":
        assert wait_until(lambda: turns.handed_again(rig, waiting), LIVE_S), \
            "the repeat is a release point"
    else:
        assert not wait_until(lambda: turns.handed_again(rig, waiting), timeout=1.0), \
            "the repeat releases nothing"


# ------------------------------------------------------------------ what the daemon reads

def test_a_reopened_copy_reads_delivered(rig, turns):
    """The copy is reopened and reported `injected` with no text: the `owed` query reads
    nothing undelivered, so the reply reminders keep working."""
    mid = _in_turn(rig, turns)
    _restart(rig)
    assert wait_until(lambda: turns.bound(rig) and _reopened(turns, mid), LIVE_S)
    assert wait_until(lambda: not _undelivered(rig, turns.qualified), LIVE_S)
    turns.session.end_turn("answer")
    _once(rig, turns, mid)


def test_a_late_ack_reads_delivered(rig, turns):
    mid = _in_turn(rig, turns)
    rig.daemon.stop()
    assert wait_until(lambda: turns.adapter.offline, LIVE_S)
    turns.session.end_turn("answer")
    rig.daemon = daemon_mod.Daemon(rig.record, clock=rig.clock,
                                   start_trim_thread=False).start()
    assert wait_until(lambda: turns.bound(rig) and _acked(rig, turns, mid), LIVE_S)
    assert wait_until(lambda: not _undelivered(rig, turns.qualified), LIVE_S)


def test_a_lower_copy_reopened_after_a_higher_one_reads_delivered(rig, turns, gate):
    """Two copies; the lower one's reopening is refused once, so the higher one is
    reopened first. The lower one is not reported `injected`, which would read the
    higher one undelivered."""
    adapter, session = turns.adapter, turns.session
    gate_open = threading.Event()
    can_inject = adapter.can_inject
    adapter.can_inject = lambda: gate_open.is_set() and can_inject()
    adapter.start()
    assert wait_until(lambda: turns.bound(rig), LIVE_S)
    low = turns.send(rig, "LOW-ONE")
    high = turns.send(rig, "HIGH-ONE")
    gate_open.set()
    assert wait_until(lambda: session.open_turn and len(adapter.in_hand.held) == 2,
                      LIVE_S)
    refused = gate.refuse("open_digest", _copy_of(adapter, low))
    _restart(rig)
    assert refused.at.wait(LIVE_S)
    assert wait_until(lambda: _reopened(turns, high), LIVE_S)
    assert wait_until(lambda: _reopened(turns, low), LIVE_S)
    assert wait_until(lambda: not _undelivered(rig, turns.qualified), LIVE_S)
    assert not _undelivered(rig, turns.qualified)
    session.end_turn("answer")
    _once(rig, turns, low, "LOW-ONE")
    _once(rig, turns, high, "HIGH-ONE")


def test_a_lower_message_in_after_a_higher_copy_reads_delivered_and_keeps_its_text(
        rig, turns):
    """A higher copy is reopened and reported `injected` with no text; then a lower
    message, held until the turn's end, goes in as new mail with its text. The copy's
    text-less `injected` goes once more behind it, so nothing reads undelivered, and
    `explain` still shows the text that went in."""
    adapter, session = turns.adapter, turns.session
    adapter.start()
    assert wait_until(lambda: turns.bound(rig), LIVE_S)
    low = _held_waiting(rig, turns, "LOW-HELD")
    high = turns.send(rig, MARK)
    assert int(low) < int(high)
    assert wait_until(lambda: turns.carried() == 1 and session.open_turn, LIVE_S)
    _restart(rig)
    assert wait_until(lambda: turns.bound(rig) and _reopened(turns, high), LIVE_S)
    session.end_turn("answer")             # acks the copy, and releases the held one
    assert wait_until(lambda: turns.carried("LOW-HELD") == 1, LIVE_S)
    assert wait_until(lambda: high not in _rows(rig, turns.qualified), LIVE_S), \
        "the copy is acked (the cursor waits below the lower one, which has a row)"

    def shown():
        return rig.daemon._last_digest_query({"identity": turns.qualified})

    assert wait_until(lambda: "LOW-HELD" in (shown()["digest"] or ""), LIVE_S), \
        "explain shows the text that went in"
    assert wait_until(lambda: shown()["through"] == high, LIVE_S), \
        "the copy's injected went once more behind it"
    assert not _undelivered(rig, turns.qualified)
    assert "LOW-HELD" in shown()["digest"]
