"""The refusals that keep a reserved name a module's own: no session binds it, nobody mails
it, a session's token never sends under it, and the daemon refuses a send under it from
any process inside a live session, or one it can't place."""

from __future__ import annotations

import builtins
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

from moxi import exit as moxi_exit
from moxi.ipc import Peer
from moxi_comms import api, claimfile, machine_line, reserved, secrets, wire
from moxi_comms.client import DaemonClient, DaemonError
from moxi_comms.daemon import Refusal
from moxi_comms.membership import (DEFAULT_PROC, SELF, TREE, CoreView, ProcView, PsutilView,
                                   Root, Unplaceable, root_of, sessions_of)
from moxi_comms.paths import daemon_socket
from moxi_comms.store import open_write
from moxi_comms.tokens import TokenStore
from moxi.store import transaction

LEAD = dict(name="captain", scope="proj-a")


def write(sql, params=()):
    conn = open_write()
    try:
        with transaction(conn) as c:
            c.execute(sql, params)
    finally:
        conn.close()


@pytest.fixture
def console(rig):
    """`console` reserved for the launcher, its token in the configured store."""
    reserved.reconcile(declared={"launcher": ["console"]}, chain=secrets.from_config())
    return rig


def console_token():
    return TokenStore().read_secret(reserved.owner("launcher"), reserved.secret_id("console"))


def bind(**kw):
    c = DaemonClient(daemon_socket()).connect()
    try:
        return c.bind(**kw)
    finally:
        c.close()


@pytest.fixture
def client(rig):
    c = DaemonClient(daemon_socket()).connect()
    yield c
    c.close()


def claim_file(key, *roots, socket=None):
    """A claim file whose roots are `roots`, as a session's adapter writes it: live while
    a tree root runs, or while `socket` answers."""
    record = {"roots": [r.as_dict() for r in roots], "state": "bound",
              "claim": {"qualified": "planner@proj-a", "name": "planner"}}
    if socket is not None:
        record["socket"] = socket
    claimfile.write(key, record)


@pytest.fixture
def listening():
    """A claim socket that answers where comms serves one, including a pipe on Windows."""
    from moxi_comms.claimhold import ClaimHolder
    from moxi_comms.paths import claim_socket

    holder = ClaimHolder(kind="codex", key="listening", keying="pid",
                         socket_path=claim_socket("listening"))
    holder.listen()
    yield str(holder.socket_path)
    holder.close()


def history(rig):
    return rig.record.history(rig.names_channel)


# --------------------------------------------------------------------------- bind

def _reserve(state):
    if state == "active":
        reserved.reconcile(declared={"launcher": ["console"]}, chain=secrets.from_config())
    elif state == "unowned":
        write("INSERT INTO reserved(name, state, note) VALUES ('console', 'unowned', "
              "'kept')")
    else:
        write("INSERT INTO reserved(name, state, note) VALUES ('console', 'conflict', "
              "'two modules declare it')")


@pytest.mark.parametrize("state", ["active", "conflict", "unowned"])
def test_no_session_binds_a_reserved_name_of_any_kind(rig, state):
    _reserve(state)
    for kind in rig.daemon.kinds.names():
        with pytest.raises(DaemonError) as e:
            bind(name="console", global_=True, adapter=kind)
        assert e.value.code == wire.NAME_RESERVED, kind
        assert "no session binds it" in str(e.value)
    assert "console" not in rig.daemon.bindings


def test_a_freed_name_binds_again(rig):
    _reserve("active")
    reserved.reconcile(declared={}, chain=secrets.from_config())
    assert bind(name="console", global_=True)["identity"]["qualified"] == "console"


# --------------------------------------------------------------------------- mail

@pytest.mark.parametrize("state", ["active", "unowned"])
def test_the_send_verb_refuses_mail_to_a_reserved_name(rig, state):
    _reserve(state)
    before = len(history(rig))
    code, out = rig.cli(["send", "--posture", "none", "console", "report"], **LEAD)
    assert code == moxi_exit.REFUSED
    assert "console is a send-only identity and receives no mail" in out
    assert len(history(rig)) == before


def test_a_conflict_row_is_not_a_send_only_name(rig):
    _reserve("conflict")
    assert not rig.daemon.resolve("console").send_only


@pytest.mark.parametrize("state", ["active", "unowned"])
def test_the_daemon_refuses_mail_to_a_reserved_name_with_the_verb_bypassed(
        rig, client, state):
    _reserve(state)
    token = client.bind(name="planner", scope="proj-a")["token"]
    before = len(history(rig))
    for names in (["console"], ["main@proj-a", "console"]):
        with pytest.raises(DaemonError) as e:
            client.send("planner@proj-a", token, machine_line.compose(names, "x"))
        assert e.value.code == wire.NOT_MAILABLE
    assert len(history(rig)) == before


def test_a_module_declaring_the_operators_name_leaves_his_mail_alone(rig, client):
    reserved.reconcile(declared={"pager": ["operator"]}, chain=secrets.from_config())
    assert not rig.daemon.resolve("operator").send_only
    token = client.bind(name="planner", scope="proj-a")["token"]
    before = len(history(rig))
    client.send("planner@proj-a", token, machine_line.compose(["operator"], "report"))
    assert len(history(rig)) == before + 1


# --------------------------------------------------------------------------- send under

def test_a_binding_token_never_sends_under_a_reserved_name(console, client):
    token = client.bind(name="planner", scope="proj-a")["token"]
    before = len(history(console))
    with pytest.raises(DaemonError) as e:
        client.send("console", token, machine_line.compose(["main@proj-a"], "x"))
    assert e.value.code == wire.NAME_RESERVED
    assert "a session's token never sends under it" in str(e.value)
    assert len(history(console)) == before


def test_send_as_from_under_a_live_bindings_claim_root_is_refused(console):
    claim_file("planner", root_of(os.getppid(), TREE))
    result = api.send_as("launcher", "console", ["main@proj-a"], "x")
    assert (result.outcome, result.refusal.code) == ("refused", "name-reserved")
    assert "from inside a session" in result.refusal.text


def test_send_as_from_a_claim_holder_itself_is_refused(console, listening):
    claim_file("planner", root_of(os.getpid(), SELF), socket=listening)
    result = api.send_as("launcher", "console", ["main@proj-a"], "x")
    assert (result.outcome, result.refusal.code) == ("refused", "name-reserved")


def test_send_as_from_a_child_of_a_self_reach_root_is_sent(console, listening):
    claim_file("loop", root_of(os.getppid(), SELF), socket=listening)
    result = api.send_as("launcher", "console", ["main@proj-a"], "x")
    assert result.outcome == "sent", result.lines()


def test_send_as_from_outside_every_session_is_sent(console):
    claim_file("elsewhere", Root(os.getpid() + 1_000_000, "0", TREE))
    result = api.send_as("launcher", "console", ["main@proj-a"], "x")
    assert result.outcome == "sent", result.lines()


def _send_from(rig, peer):
    return rig.daemon._send(SimpleNamespace(peer=peer), {
        "as": "console", "token": console_token(),
        "content": machine_line.compose(["main@proj-a"], "x")})


def test_a_peer_with_no_pid_is_refused_as_unplaceable(console):
    with pytest.raises(Refusal) as e:
        _send_from(console, Peer(None, None, None))
    assert e.value.code == wire.NAME_RESERVED
    assert "can't tell whether this process is inside a session" in str(e.value)


def test_a_peer_that_has_gone_is_refused_as_unplaceable(console):
    from moxi.proc import ProcId

    with pytest.raises(Refusal) as e:
        _send_from(console, Peer(os.getpid(), getattr(os, "getuid", lambda: None)(),
                                 ProcId(os.getpid(), 1.0)))
    assert "can't tell" in str(e.value)


class Blind(type(DEFAULT_PROC)):
    """This platform's process reader, except that one pid can't be read."""

    def __init__(self, hidden):
        super().__init__()
        self.hidden = hidden

    def stat(self, pid):
        return None if pid == self.hidden else super().stat(pid)

    def read_stat(self, pid):
        read = super().read_stat(pid)
        return type(read)(None) if pid == self.hidden else read


def test_a_peer_whose_ancestor_cant_be_read_is_refused(console):
    console.daemon.proc_view = Blind(os.getppid())
    result = api.send_as("launcher", "console", ["main@proj-a"], "x")
    assert (result.outcome, result.refusal.code) == ("refused", "name-reserved")
    assert "can't tell whether this process is inside a session" in result.refusal.text
    console.daemon.proc_view = type(DEFAULT_PROC)()
    assert api.send_as("launcher", "console", ["main@proj-a"], "x").outcome == "sent"


# --------------------------------------------------------------------------- the walk

class Table(ProcView):
    def __init__(self, table, *, gone=()):
        super().__init__()
        self.table = table
        self.gone_pids = set(gone)

    def stat(self, pid):
        return self.table.get(pid)

    def gone(self, pid):
        return pid in self.gone_pids


def test_the_strict_walk_raises_on_a_process_it_cant_read_before_the_top():
    view = Table({30: (20, "c"), 20: (10, "b")})          # 10 can't be read
    files = [("k", [Root(99, "z", TREE)])]
    assert sessions_of(30, files, view) == []
    with pytest.raises(Unplaceable) as e:
        sessions_of(30, files, view, strict=True)
    assert e.value.pid == 10


def test_the_strict_walk_ends_at_a_gone_parent():
    view = Table({30: (20, "30"), 20: (10, "20")}, gone={10})
    files = [("k", [Root(99, "99", TREE)])]
    assert sessions_of(30, files, view, strict=True) == []


def test_the_strict_walk_finds_a_root_below_a_gone_parent():
    view = Table({30: (20, "30"), 20: (10, "20")}, gone={10})
    assert sessions_of(
        30, [("k", [Root(20, "20", TREE)])], view, strict=True) == ["k"]


def test_the_walk_stops_before_a_newer_process_reusing_the_parent_pid():
    view = Table({30: (20, "30"), 20: (1, "31"), 1: (0, "1")})
    files = [("k", [Root(20, "31", TREE)])]
    assert list(view.ancestry(30, strict=True)) == [(30, "30")]
    assert sessions_of(30, files, view, strict=True) == []


def test_the_walk_continues_when_parent_and_child_start_times_equal():
    view = Table({30: (20, "100"), 20: (1, "100"), 1: (0, "1")})
    assert list(view.ancestry(30, strict=True)) == [(30, "100"), (20, "100"), (1, "1")]


@pytest.mark.parametrize(
    ("child_start", "parent_start"),
    [("not-a-number", "20"), ("30", "not-a-number")],
)
def test_the_walk_continues_when_a_start_time_cannot_be_parsed(child_start, parent_start):
    view = Table({30: (20, child_start), 20: (1, parent_start), 1: (0, "1")})
    assert list(view.ancestry(30, strict=True)) == [
        (30, child_start), (20, parent_start), (1, "1")]


def test_the_strict_walk_ends_at_a_process_with_no_parent():
    view = Table({30: (20, "c"), 20: (1, "b"), 1: (0, "a")})
    assert sessions_of(30, [("k", [Root(99, "z", TREE)])], view, strict=True) == []
    assert sessions_of(30, [("k", [Root(20, "b", TREE)])], view, strict=True) == ["k"]


def test_the_strict_walk_meets_a_root_before_an_unreadable_ancestor():
    view = Table({30: (20, "c"), 20: (10, "b")})
    assert sessions_of(30, [("k", [Root(20, "b", TREE)])], view, strict=True) == ["k"]


@pytest.mark.parametrize(
    ("exc", "gone"),
    [("NoSuchProcess", True), ("AccessDenied", False)],
)
def test_the_psutil_reader_distinguishes_gone_from_unreadable(monkeypatch, exc, gone):
    import psutil

    def process(pid):
        raise getattr(psutil, exc)(pid)

    monkeypatch.setattr(psutil, "Process", process)
    read = PsutilView().read_stat(40)
    assert read.value is None
    assert read.gone is gone


@pytest.mark.parametrize(("gone", "readable_parent"), [(True, False), (False, True)])
def test_the_psutil_reader_needs_both_zombie_fields_to_call_it_gone(
        monkeypatch, gone, readable_parent):
    import psutil

    class Zombie:
        def ppid(self):
            if readable_parent:
                return 1
            raise psutil.ZombieProcess(40)

        def create_time(self):
            raise psutil.ZombieProcess(40)

    monkeypatch.setattr(psutil, "Process", lambda pid: Zombie())
    read = PsutilView().read_stat(40)
    assert read.value is None
    assert read.gone is gone


@pytest.mark.parametrize(("kill_exc", "gone"),
                         [(ProcessLookupError(), True), (PermissionError(), False)])
def test_the_proc_reader_confirms_a_missing_real_pid_dir(monkeypatch, kill_exc, gone):
    def missing(_path, *args, **kwargs):
        raise FileNotFoundError

    def check(_pid, _sig):
        raise kill_exc

    real_open = builtins.open

    def open_stat(path, *args, **kwargs):
        if str(path) == "/proc/40/stat":
            raise FileNotFoundError
        return real_open(path, *args, **kwargs)

    from moxi_comms import membership

    monkeypatch.setattr(membership, "_WINDOWS", False)
    monkeypatch.setattr(os, "stat", missing)
    monkeypatch.setattr(os, "kill", check)
    monkeypatch.setattr(builtins, "open", open_stat)
    read = ProcView(root="/proc").read_stat(40)
    assert read.gone is gone


@pytest.mark.parametrize("exists", [True, False])
def test_the_proc_reader_sends_no_signal_on_windows(monkeypatch, exists):
    """On Windows signal 0 is Ctrl-C to the whole console group: the /proc reader asks
    the process table whether a pid runs instead."""
    import psutil

    from moxi_comms import membership

    sent = []
    real_open = builtins.open

    def open_stat(path, *args, **kwargs):
        if str(path) == "/proc/40/stat":
            raise FileNotFoundError
        return real_open(path, *args, **kwargs)

    def missing(_path, *args, **kwargs):
        raise FileNotFoundError

    monkeypatch.setattr(membership, "_WINDOWS", True)
    monkeypatch.setattr(psutil, "pid_exists", lambda pid: exists)
    monkeypatch.setattr(os, "kill", lambda pid, sig: sent.append((pid, sig)))
    monkeypatch.setattr(os, "stat", missing)
    monkeypatch.setattr(builtins, "open", open_stat)
    read = ProcView(root="/proc").read_stat(40)
    assert sent == []
    assert (read.value, read.gone) == (None, not exists)


def test_the_proc_reader_keeps_tmp_dir_missing_behavior(tmp_path):
    present = tmp_path / "40"
    present.mkdir()
    view = ProcView(root=str(tmp_path))
    assert not view.read_stat(40).gone
    assert view.read_stat(41).gone


@pytest.mark.skipif(not sys.platform.startswith("linux"),
                    reason="compares the psutil reader with Linux's /proc reader")
def test_the_psutil_reader_gives_the_proc_readers_ancestry():
    pids = [p for p, _ in ProcView().ancestry(os.getpid())]
    assert [p for p, _ in PsutilView().ancestry(os.getpid())] == pids
    assert pids[0] == os.getpid() and len(pids) > 1


def test_the_default_reader_is_the_cores_and_keeps_each_systems_start_spelling():
    assert isinstance(DEFAULT_PROC, CoreView)
    seam = ProcView() if sys.platform.startswith("linux") else PsutilView()
    assert list(CoreView().ancestry(os.getpid())) == list(seam.ancestry(os.getpid()))


def test_the_default_reader_reads_an_ended_process_as_gone():
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait()
    read = CoreView().read_stat(child.pid)
    assert (read.value, read.gone) == (None, True)


# --------------------------------------------------------------------------- a program's name

@pytest.fixture
def ticker(rig):
    """`ticker` registered by a program, its token in the configured store."""
    reserved.register("ticker", chain=secrets.from_config())
    return rig


def ticker_token():
    return TokenStore().read_secret(reserved.program_owner(),
                                    reserved.program_secret_id("ticker"))


def test_no_session_binds_a_programs_name_of_any_kind(ticker):
    for kind in ticker.daemon.kinds.names():
        with pytest.raises(DaemonError) as e:
            bind(name="ticker", global_=True, adapter=kind)
        assert e.value.code == wire.NAME_RESERVED, kind
        assert str(e.value).startswith("ticker is a send-only name a program registered: "
                                       "no session binds it")
    assert "ticker" not in ticker.daemon.bindings


def test_a_removed_programs_name_binds_again(ticker):
    reserved.remove_program("ticker", chain=secrets.from_config())
    assert bind(name="ticker", global_=True)["identity"]["qualified"] == "ticker"


def test_a_binding_token_never_sends_under_a_programs_name(ticker, client):
    token = client.bind(name="planner", scope="proj-a")["token"]
    before = len(history(ticker))
    with pytest.raises(DaemonError) as e:
        client.send("ticker", token, machine_line.compose(["main@proj-a"], "x"))
    assert e.value.code == wire.NAME_RESERVED
    assert "ticker is a send-only name a program registered: a session's token never " \
        "sends under it" in str(e.value)
    assert len(history(ticker)) == before


def test_a_send_under_a_programs_name_from_outside_every_session_is_posted(ticker,
                                                                         client):
    claim_file("elsewhere", Root(os.getpid() + 1_000_000, "0", TREE))
    answer = client.send("ticker", ticker_token(), machine_line.compose(
        ["main@proj-a"], "x", posture=machine_line.POSTURE_NONE))
    msg = ticker.record.get_message(answer["message_id"])
    assert (msg.author_id, msg.author_kind) == ("ticker", "reserved")


def test_a_send_under_a_programs_name_from_inside_a_session_is_refused(ticker, client):
    claim_file("planner", root_of(os.getppid(), TREE))
    with pytest.raises(DaemonError) as e:
        client.send("ticker", ticker_token(), machine_line.compose(["main@proj-a"], "x"))
    assert e.value.code == wire.NAME_RESERVED
    assert "from inside a session" in str(e.value)


def test_a_send_under_a_programs_name_from_an_unplaced_peer_is_refused(ticker):
    with pytest.raises(Refusal) as e:
        ticker.daemon._send(SimpleNamespace(peer=Peer(None, None, None)), {
            "as": "ticker", "token": ticker_token(),
            "content": machine_line.compose(["main@proj-a"], "x")})
    assert e.value.code == wire.NAME_RESERVED
    assert "can't tell whether this process is inside a session" in str(e.value)


def test_a_wrong_token_never_sends_under_a_programs_name(ticker, client):
    with pytest.raises(DaemonError) as e:
        client.send("ticker", "not-the-token", machine_line.compose(["main@proj-a"], "x"))
    assert e.value.code == wire.CREDENTIAL


def test_an_unowned_name_sends_nothing_with_words_for_either_holder(rig, client):
    write("INSERT INTO reserved(name, state) VALUES ('ticker', 'unowned')")
    with pytest.raises(DaemonError) as e:
        client.send("ticker", "anything", machine_line.compose(["main@proj-a"], "x"))
    assert str(e.value).startswith("ticker is a send-only name nothing holds")
