"""The claim socket's ops and who may call each, the membership rule, the claim file,
the cursor's hold guard, and the adapter states' transitions."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from claim_kit import FakeProc, World
from conftest import CHECKS_MODE_BITS
from moxi_comms import claimfile, claimhold
from moxi_comms.claimhold import NOT_HEADLESS, NOT_INSIDE, NOT_JOINED, ClaimHolder
from moxi_comms.membership import SELF, TREE, ProcView, Root, inside, root_of, sessions_of
from moxi_comms.paths import claim_socket

PLANNER, REVIEWER = "planner@proj-a", "reviewer@proj-a"


@pytest.fixture
def world(rig):
    w = World()
    yield w
    w.stop()


def pair(world):
    """Two sessions of the same scope, each bound under its own name."""
    return world.session("planner"), world.session("reviewer")


# --------------------------------------------------------------------------- membership

def test_the_nearest_root_decides_and_sessions_nest():
    proc = FakeProc()
    outer = proc.spawn()
    mid = proc.child(outer)
    inner = proc.child(mid)
    leaf = proc.child(inner)
    table = [("outer", [Root(outer, f"s{outer}", TREE)]),
             ("inner", [Root(inner, f"s{inner}", TREE)])]
    assert sessions_of(mid, table, proc) == ["outer"]
    assert sessions_of(leaf, table, proc) == ["inner"]      # never the outer one
    assert sessions_of(proc.spawn(), table, proc) == []      # inside no session


def test_a_self_root_admits_only_itself_and_may_hold_several_bindings():
    proc = FakeProc()
    loop = proc.spawn()
    turn = proc.child(loop)
    stray = proc.child(loop)
    table = [("operator", [Root(loop, f"s{loop}", SELF)]),
             ("archivist", [Root(loop, f"s{loop}", SELF), Root(turn, f"s{turn}", TREE)])]
    assert sorted(sessions_of(loop, table, proc)) == ["archivist", "operator"]
    assert sessions_of(turn, table, proc) == ["archivist"]
    assert sessions_of(proc.child(turn), table, proc) == ["archivist"]
    assert sessions_of(stray, table, proc) == []
    assert not inside(turn, "operator", table, proc)


def test_a_reused_pid_is_not_its_dead_root():
    proc = FakeProc()
    root = proc.spawn()
    child = proc.child(root)
    table = [("dead", [Root(root, "an-earlier-start", TREE)])]
    assert sessions_of(child, table, proc) == []
    assert not claimfile.tree_root_alive({"roots": [table[0][1][0].as_dict()]}, proc)


@pytest.mark.skipif(not os.path.isdir("/proc/self"),
                    reason="the /proc reader runs only on Linux; Windows and macOS have no "
                           "/proc and read processes through psutil")
def test_the_real_proc_reads_a_start_time_and_a_parent():
    view = ProcView()
    me = root_of(os.getpid())
    assert me is not None and me.start.isdigit()
    assert view.parent(os.getpid()) == os.getppid()
    assert view.alive(os.getpid(), me.start)
    assert not view.alive(os.getpid(), str(int(me.start) + 1))


# --------------------------------------------------------------------------- classes

def test_claim_answers_inside_the_session_only(rig, world):
    p, n = pair(world)
    answer = world.call(p, p.verb_pid, "claim")
    assert answer["claim"]["qualified"] == PLANNER
    assert "protocol" not in answer and answer["token"] == p.holder.token
    stranger = world.proc.spawn()
    answer = world.call(p, stranger, "claim")
    assert not answer["ok"] and answer["error"] == NOT_INSIDE
    assert set(answer) == {"ok", "error", "not_inside"}
    answer = world.call(n, p.verb_pid, "claim")               # P's verb on N's socket
    assert not answer["ok"] and answer["error"] == NOT_INSIDE
    assert world.call(n, n.verb_pid, "claim")["claim"]["qualified"] == REVIEWER


def test_state_answers_anyone_and_carries_nothing_to_send_as(rig, world):
    p, n = pair(world)
    answer = world.call(p, world.proc.spawn(), "state")
    assert answer["ok"] and answer["claim"] == PLANNER
    assert world.call(p, n.verb_pid, "state")["claim"] == PLANNER
    # the trimmed answer, and nothing in it to send as
    assert set(answer) == {"ok", "state", "kind", "key", "claim", "claim_name", "lost"}
    assert p.holder.token not in str(answer)


def test_the_real_socket_reads_the_callers_pid(rig, tmp_path):
    """SO_PEERCRED through a real socket: a real subprocess outside every recorded
    root is refused `claim` and answered `state`."""
    me = root_of(os.getpid(), SELF)
    h = ClaimHolder(kind="codex", key="real-test", keying="pid",
                    socket_path=claim_socket("c"), roots=[me])
    h.start_launch({"name": "x", "scope": "proj-a", "qualified": "x@proj-a",
                    "directors": []})
    h.state = claimfile.BOUND
    h.listen()
    try:
        assert claimhold.call(h.socket_path, "claim")["claim"]["qualified"] == "x@proj-a"
        code = ("import sys,json\nfrom moxi_comms import claimhold\n"
                "a=claimhold.call(sys.argv[1],'claim'); b=claimhold.call(sys.argv[1],'state')\n"
                "print(json.dumps([a.get('error'), b.get('claim')]))")
        out = subprocess.run([sys.executable, "-c", code, str(h.socket_path)],
                             capture_output=True, text=True, check=True).stdout
        assert NOT_INSIDE in out and "x@proj-a" in out
    finally:
        h.close()


def _holder(tmp_path, **claim):
    h = ClaimHolder(kind="codex", key="end-test", keying="pid",
                    socket_path=claim_socket("c"), roots=[root_of(os.getpid(), SELF)])
    h.start_launch({"name": "x", "scope": "proj-a", "qualified": "x@proj-a",
                    "directors": [], **claim})
    h.state = claimfile.BOUND
    return h


def test_end_answers_any_caller_of_a_headless_claim_and_runs_its_end(rig, tmp_path):
    import threading

    h = _holder(tmp_path, headless=True, exit=["done"])
    ended = threading.Event()
    h.on_end = ended.set
    h.listen()
    try:
        code = ("import sys,json\nfrom moxi_comms import claimhold\n"
                "print(json.dumps(claimhold.call(sys.argv[1],'end')))")
        out = subprocess.run([sys.executable, "-c", code, str(h.socket_path)],
                             capture_output=True, text=True, check=True).stdout
        assert '"ending": true' in out and '"ok": true' in out
        assert ended.wait(10)
        record = claimfile.read("end-test")
        assert record["claim"]["headless"] is True and record["claim"]["exit"] == ["done"]
    finally:
        h.close()


@pytest.mark.parametrize("claim", [{}, {"headless": False}])
def test_end_is_refused_on_a_claim_that_is_not_headless(rig, tmp_path, claim):
    h = _holder(tmp_path, **claim)
    h.on_end = lambda: pytest.fail("a session that is not headless is not ended")
    answer = h.dispatch("end", os.getpid())
    assert answer == {"ok": False, "error": NOT_HEADLESS, "not_headless": True}
    h.close()


def test_end_with_no_end_to_run_is_refused(rig, tmp_path):
    h = _holder(tmp_path, headless=True, exit=["done"])
    assert h.dispatch("end", os.getpid())["error"] == NOT_HEADLESS
    h.close()


def test_leave_answers_a_caller_inside_a_joined_session_and_runs_its_leave(rig, world):
    p = world.session("planner")
    p.holder.start_joined({"project": "proj-a"})
    p.holder.mark_joined()
    left = threading.Event()
    p.holder.on_leave = left.set
    stranger = world.proc.spawn()
    answer = world.call(p, stranger, "leave")
    assert answer["error"] == NOT_INSIDE and not left.is_set()
    assert world.call(p, p.verb_pid, "leave") == {"ok": True, "leaving": True}
    assert left.wait(10)


def test_leave_is_refused_on_a_claim_that_is_not_joined_or_still_pending(rig, world):
    p = world.session("planner")
    p.holder.on_leave = lambda: pytest.fail("a launched session does not leave")
    refused = {"ok": False, "error": NOT_JOINED, "not_joined": True}
    assert world.call(p, p.verb_pid, "leave") == refused
    p.holder.start_joined({})
    assert world.call(p, p.verb_pid, "leave") == refused, "pending"


def test_the_socket_names_every_op_it_answers(rig, tmp_path):
    from moxi import ipc

    h = _holder(tmp_path)
    with pytest.raises(ipc.RpcError, match="claim, state, mail, end, leave"):
        h.dispatch("stop", os.getpid())
    h.close()


def test_mail_answers_any_caller_with_ids_and_times_only(rig, tmp_path):
    """`mail` answers a caller outside the session: what the ledger owes and the last
    refusal, with no body and no token."""
    h = _holder(tmp_path)
    h.token = "tok-secret"
    answer = h.dispatch("mail", None)
    assert answer == {"ok": True, "kind": "codex", "key": "end-test", "owed": None,
                      "last_refusal": None}
    h.owed_reader = lambda: [{"message_id": "101", "author": "lead@proj-a",
                              "delivered_at": 1000.0, "why": "peer", "text": "body"}]
    h.note_refusal("lead@proj-a is held by another session", at=2000.0)
    answer = h.dispatch("mail", None)
    assert answer["owed"] == [{"message_id": "101", "author": "lead@proj-a",
                               "delivered_at": 1000.0, "why": "peer"}]
    assert answer["last_refusal"] == {"words": "lead@proj-a is held by another session",
                                      "at": 2000.0}
    assert "body" not in str(answer) and "tok-secret" not in str(answer)
    h.close()


def test_a_claim_servers_refused_register_is_its_last_refusal(rig, tmp_path):
    from moxi_comms.claimhold import ClaimServer
    from moxi_comms.paths import daemon_socket

    first = ClaimServer("keeper", "proj-a", kind="codex", arm=True,
                        daemon_socket=daemon_socket()).start()
    second = ClaimServer("keeper", "proj-a", kind="codex",
                         daemon_socket=daemon_socket())
    try:
        assert first.holder.state == claimfile.BOUND
        second.start()
        assert second._register_once() is False
        answer = second.holder.dispatch("mail", None)
        assert answer["owed"] is None
        assert "keeper@proj-a" in answer["last_refusal"]["words"]
        assert first.holder.dispatch("mail", None)["last_refusal"] is None
    finally:
        second.stop()
        first.stop()


# --------------------------------------------------------------------------- transitions

def test_a_name_held_elsewhere_moves_a_held_claim_to_standby_and_leaves_a_launch_waiting(
        rig, world):
    from moxi_comms.client import DaemonError
    p = world.session("planner")
    late = world.session("planner", bind=False)
    with pytest.raises(DaemonError) as e:
        late.bind()
    holder = (e.value.data.get("holder") or {}).get("qualified")
    late.holder.name_refused(holder)
    assert late.state == "waiting" and late.holder.claim
    p.holder.name_refused(holder)                 # as if its register were refused now
    assert p.state == "standby" and p.holder.lost == PLANNER and p.holder.claim is None


def test_the_file_holds_the_recorded_keys_and_goes_with_a_clean_stop(rig, world):
    p, n = pair(world)
    rec = n.record()
    for key in ("roots", "launch_session", "hold", "lost"):
        assert key in rec
    assert "exact_slot" not in rec and "slot" not in rec["claim"]
    assert rec["state"] == "bound" and rec["claim"]["qualified"] == REVIEWER
    assert n.holder.token not in str(rec)
    for key in ("for", "pass_from", "launch_argv", "retired", "contingent",
                "contingent_to", "grants"):                  # keys an older file carried
        assert key not in rec
    assert "temp" not in rec["claim"]
    if CHECKS_MODE_BITS:
        assert oct(os.stat(claimfile.file_for(n.key)).st_mode)[-3:] == "600"
    n.stop()
    assert claimfile.read(n.key) is None


def test_a_claim_file_is_written_through_the_cores_replace(rig, monkeypatch):
    """The file goes in by `moxi.files.replace`, which Windows needs: there a reader
    holding the file open (a sender reading it, a test polling it) refuses a plain
    `os.replace` for a moment, and an adapter's offline write was lost."""
    from moxi import files

    real, calls = files.replace, []

    def spy(src, dst):
        calls.append(os.fspath(dst))
        real(src, dst)

    monkeypatch.setattr(files, "replace", spy)
    target = claimfile.write("replace-test", {"state": "offline"})
    assert calls == [os.fspath(target)]
    assert claimfile.read("replace-test")["state"] == "offline"


def test_a_claim_files_removal_waits_out_a_reader(tmp_path, monkeypatch):
    from moxi import files

    monkeypatch.setenv("MOXI_COMMS_RUNTIME_DIR", str(tmp_path))
    key = "remove-test"
    target = claimfile.write(key, {"state": "offline"})
    real_unlink = Path.unlink
    refusals = []

    def unlink(self, *, missing_ok=False):
        if self == target and len(refusals) < 2:
            refusals.append(self)
            raise PermissionError(13, "sharing violation")
        return real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(files, "_WINDOWS", True)
    monkeypatch.setattr(Path, "unlink", unlink)
    claimfile.remove(key)
    assert refusals == [target, target]
    assert not target.exists()
    claimfile.remove(key)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows readers can block unlink")
def test_on_windows_a_claim_file_another_process_reads_goes_once_it_lets_go(tmp_path, monkeypatch):
    from moxi import files

    monkeypatch.setenv("MOXI_COMMS_RUNTIME_DIR", str(tmp_path))
    key = "remove-test"
    target = claimfile.write(key, {"state": "offline"})
    monkeypatch.setattr(files, "REPLACE_RETRY", 10)
    code = (
        "import sys\n"
        "with open(sys.argv[1], 'rb'):\n"
        "    print('open', flush=True)\n"
        "    sys.stdin.read(1)\n"
    )
    with subprocess.Popen(
        [sys.executable, "-I", "-c", code, str(target)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as reader:
        try:
            assert reader.stdout.readline().strip() == "open"
            release = threading.Timer(0.3, reader.stdin.close)
            release.start()
            try:
                claimfile.remove(key)
            finally:
                release.cancel()
                release.join()
            assert not target.exists()
            reader.stdin.close()
            assert reader.wait(timeout=10) == 0
        finally:
            if reader.poll() is None:
                reader.kill()


def test_an_old_files_passing_state_loads_as_standby(rig, tmp_path):
    """A claim file left by an older process may say
    `state: passing`: it loads as `standby`, holding nothing and registering nothing."""
    h = ClaimHolder(kind="claude-shim", key="old-passing", keying="session",
                    socket_path=claim_socket("c"), roots=[])
    h.load({"state": "passing", "hold": 3, "lost": None,
            "claim": {"name": "planner", "scope": "proj-a", "global": False,
                      "qualified": PLANNER, "slot": 2, "tier": None, "directors": []}})
    assert h.state == "standby"
    assert "slot" not in h.claim
    assert h.token is None
    assert not h.holds and not h.may_register()
    h.listen()
    try:
        answer = claimhold.call(h.socket_path, "state")
        assert answer["ok"] and answer["state"] == "standby" and answer["claim"] is None
    finally:
        h.close()


def test_a_bind_rebuilds_the_claim_from_current_fields(rig, tmp_path):
    h = ClaimHolder(kind="claude-shim", key="old-claim", keying="session",
                    socket_path=claim_socket("c"), roots=[])
    h.claim = {"name": "planner", "scope": "proj-a", "global": False,
               "qualified": PLANNER, "tier": None, "directors": [], "stale": "old"}
    h.bound({"identity": {"name": "planner", "scope": "proj-a",
                          "qualified": PLANNER, "tier": "chosen"},
             "token": "new-token"})
    assert h.claim == {"name": "planner", "scope": "proj-a", "global": False,
                       "qualified": PLANNER, "tier": "chosen", "directors": []}
    assert h.token == "new-token"


def test_a_bind_keeps_a_headless_claims_mark_and_rule(rig, tmp_path):
    h = ClaimHolder(kind="codex", key="headless-claim", keying="pid",
                    socket_path=claim_socket("c"), roots=[])
    h.claim = {"name": "planner", "scope": "proj-a", "global": False,
               "qualified": PLANNER, "tier": None, "directors": [], "headless": True,
               "exit": ["idle=5m", "cold"]}
    h.bound({"identity": {"name": "planner", "scope": "proj-a",
                          "qualified": PLANNER, "tier": "chosen"}})
    assert (h.claim["headless"], h.claim["exit"]) == (True, ["idle=5m", "cold"])


def test_a_cursor_moves_only_in_the_hold_its_digest_was_injected_under(rig, world):
    p, n = pair(world)
    mark = p.holder.hold_mark()
    assert mark == (PLANNER, 1) and p.holder.may_advance(mark)
    assert not p.holder.may_advance((PLANNER, 2))                # another hold
    assert not p.holder.may_advance((REVIEWER, 1))               # another name
    assert not p.holder.may_advance(None)
    assert not n.holder.may_advance(mark)
    p.holder.went_offline()                                      # still held, same hold
    assert p.state == "offline" and p.holder.may_advance(mark)
    assert p.holder.token is None
    p.holder.name_refused(PLANNER)                               # the name went elsewhere
    assert p.state == "standby" and p.holder.hold_mark() is None
    assert not p.holder.may_advance(mark)
