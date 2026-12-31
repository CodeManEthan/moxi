"""A `claude` session nobody launched joins comms (`adapters.joined`).

Its claim: keyed by the pid and start time of `claude`, written pending, and joined only
once a handler has taken the adapter's word `bound`. Every reader of claims passes over
a pending one, and the daemon's sweep removes one whose adapter's lock nobody holds.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
import time

import pytest
from conftest import wait_until

from moxi import files
from moxi_comms import claimfile, paths
from moxi_comms.adapters import joined, respawn, session, word
from moxi_dev.testing import PROC_WAIT_S
from moxi_comms.claimhold import ClaimHolder
from moxi_comms.membership import DEFAULT_PROC, TREE, Root

WITH = {"project": "proj-a", "steered_by": None, "lead": None, "comms": None,
        "work_dir": "/work", "config_dir": None, "no_start_text": None,
        "request_id": None}


def own_key() -> str:
    return claimfile.joined_key(os.getpid(), DEFAULT_PROC.start_time(os.getpid()))


def joined_holder(key: str, *, pending: bool = True) -> ClaimHolder:
    """A holder of a joined claim rooted at this process, saved."""
    root = Root(os.getpid(), DEFAULT_PROC.start_time(os.getpid()), TREE)
    holder = ClaimHolder(kind=respawn.CLAUDE_KIND, key=key,
                         socket_path=paths.claim_socket(key), roots=[root])
    holder.start_joined(WITH)
    holder.claim = {"name": "planner", "scope": "global", "global": True,
                    "qualified": "planner", "tier": None, "directors": [],
                    "policy_directors": []}
    holder.state = claimfile.BOUND
    holder.save()
    if not pending:
        holder.mark_joined()
    return holder


# ------------------------------------------------------------------ the claim

def test_the_key_is_the_pid_and_start_of_claude_never_a_uuid():
    assert claimfile.joined_key(4321, "98765") == "joined-4321-98765"


def test_a_joined_claim_is_written_pending_with_what_a_new_adapter_needs():
    key = own_key()
    holder = joined_holder(key)
    record = claimfile.read(key)
    assert record["joined"] is True and record["pending"] is True
    assert record["joined_with"] == WITH
    assert "token" not in str(record)
    holder.mark_joined()
    assert claimfile.read(key)["pending"] is False
    assert claimfile.is_joined(claimfile.read(key))


def test_a_launched_sessions_claim_carries_no_joined_field():
    holder = ClaimHolder(kind=respawn.CLAUDE_KIND, key="k1",
                         socket_path=paths.claim_socket("k1"))
    holder.start_launch({"name": "planner", "qualified": "planner"})
    record = claimfile.read("k1")
    assert not {"joined", "pending", "joined_with"} & set(record)
    holder.mark_joined()
    assert "pending" not in claimfile.read("k1")


def test_a_joined_claim_loads_again_as_it_was_written():
    key = own_key()
    joined_holder(key, pending=False)
    again = ClaimHolder(kind=respawn.CLAUDE_KIND, key=key,
                        socket_path=paths.claim_socket(key))
    again.load(claimfile.read(key))
    assert (again.joined, again.pending, again.joined_with) == (True, False, WITH)
    again.save()
    assert claimfile.read(key)["joined_with"] == WITH


# ------------------------------------------------------------------ its readers

def test_a_pending_claim_holds_no_name_and_is_no_live_or_gone_session():
    key = own_key()
    joined_holder(key)
    record = claimfile.read(key)
    assert claimfile.is_pending(record)
    assert claimfile.held_identity(record) is None
    assert not claimfile.is_live(record)
    assert not claimfile.adapter_gone(record)
    assert key not in dict(claimfile.live_records())
    assert key not in dict(claimfile.gone_records())
    assert key in dict(claimfile.pending_records())


def test_a_joined_claim_whose_word_was_taken_is_read_as_any_claim():
    key = own_key()
    joined_holder(key, pending=False)
    record = claimfile.read(key)
    assert claimfile.held_identity(record) == "planner"
    assert claimfile.is_live(record)
    assert claimfile.adapter_gone(record)          # nothing serves its socket here
    assert key not in dict(claimfile.pending_records())


# ------------------------------------------------------------------ the sweep

def test_the_sweep_removes_a_pending_claim_whose_lock_nobody_holds():
    key = own_key()
    joined_holder(key)
    assert respawn.sweep_pending() == [key]
    assert claimfile.read(key) is None


def test_the_sweep_leaves_a_pending_claim_whose_adapter_holds_its_lock():
    key = own_key()
    joined_holder(key)
    with files.lock(respawn.lock_path(key), timeout_s=0):
        assert respawn.sweep_pending() == []
    assert claimfile.is_pending(claimfile.read(key))


def test_the_sweep_leaves_a_joined_claim_and_a_launched_one():
    key = own_key()
    joined_holder(key, pending=False)
    ClaimHolder(kind=respawn.CLAUDE_KIND, key="k2",
                socket_path=paths.claim_socket("k2")).start_launch({"name": "x"})
    assert respawn.sweep_pending() == []
    assert claimfile.read(key) and claimfile.read("k2")


def test_the_daemons_start_sweep_removes_a_pending_claim_first(monkeypatch):
    key = own_key()
    joined_holder(key)
    replaced = []
    monkeypatch.setattr(respawn.Respawner, "replace",
                        lambda self, k, r, at: replaced.append(k))
    respawner = respawn.Respawner(threading.Event(), systemd_run=None,
                                  wrapper_replaces=False)
    respawner.sweep().join(10)
    assert claimfile.read(key) is None and replaced == []


# ------------------------------------------------------------------ the locks

def test_threads_of_one_process_queue_for_a_lock_file(tmp_path):
    path = tmp_path / "k.lock"
    order = []
    with joined.key_lock(path, timeout_s=0):
        thread = threading.Thread(target=lambda: _take(path, order))
        thread.start()
        thread.join(0.3)
        assert thread.is_alive() and order == []
        order.append("first")
    thread.join(10)
    assert order == ["first", "second"]


def _take(path, order) -> None:
    with joined.key_lock(path, timeout_s=10):
        order.append("second")


def test_a_lock_another_thread_holds_past_the_timeout_raises_lock_timeout(tmp_path):
    path = tmp_path / "k.lock"
    raised = []

    def take() -> None:
        try:
            with joined.key_lock(path, timeout_s=0.1):
                pass
        except files.LockTimeout:
            raised.append(True)

    with joined.key_lock(path, timeout_s=0):
        thread = threading.Thread(target=take)
        thread.start()
        thread.join(10)
    assert raised == [True]


def test_the_handlers_lock_is_named_for_the_key_beside_the_claim_files():
    path = joined.handler_lock_path("joined-1-2")
    assert path.parent == claimfile.claim_dir()
    assert path.name == "joined-joined-1-2.lock"


# ------------------------------------------------------------------ the late adapter
#
# The whole join, for real: a stand-in `claude` (a sleeping process), the rig's daemon in
# this process and the scratch home the `env` fixture made, the adapter started as the
# handler starts it.

NAME = "joiner"


def binding(rig, qualified=NAME):
    with rig.daemon._lock:
        return rig.daemon.bindings.get(qualified)


@pytest.fixture
def claude():
    """A stand-in `claude`: `(pid, start)`, ended after the test."""
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
    assert wait_until(lambda: DEFAULT_PROC.start_time(proc.pid) is not None,
                      timeout=PROC_WAIT_S)
    yield proc.pid, DEFAULT_PROC.start_time(proc.pid)
    proc.kill()
    proc.wait(PROC_WAIT_S)


def join_now(claude, **kw):
    pid, start = claude
    kw.setdefault("wait_s", PROC_WAIT_S)
    kw.setdefault("env", dict(os.environ))
    return joined.join(NAME, harness_pid=pid, harness_start=start, **kw)


def all_let_go(key) -> bool:
    """Nothing of the join is left: no claim file, no name, no adapter's lock."""
    return (claimfile.read(key) is None and not files.lock_held(respawn.lock_path(key)))


def test_a_join_binds_the_name_and_lists_it_and_its_claim_is_joined(rig, claude):
    said = join_now(claude, session_id="5e55a1d0-0000-4000-8000-0000000000d1")
    assert said == joined.Answer(joined.JOINED, NAME)
    key = claimfile.joined_key(*claude)
    assert binding(rig) is not None
    record = claimfile.read(key)
    assert claimfile.is_joined(record)
    assert [r["pid"] for r in record["roots"]] == [claude[0]]
    assert record["joined_with"]["work_dir"] is None or record["joined_with"]["work_dir"]
    assert files.lock_held(respawn.lock_path(key)), "the adapter holds its lock"


def test_the_end_of_claude_frees_the_name_and_leaves_no_file(rig):
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
    try:
        assert wait_until(lambda: DEFAULT_PROC.start_time(proc.pid), timeout=PROC_WAIT_S)
        found = (proc.pid, DEFAULT_PROC.start_time(proc.pid))
        assert join_now(found).state == joined.JOINED
    finally:
        proc.kill()
        proc.wait(PROC_WAIT_S)
    assert wait_until(lambda: binding(rig) is None, timeout=PROC_WAIT_S)
    assert wait_until(lambda: all_let_go(claimfile.joined_key(*found)),
                      timeout=PROC_WAIT_S)


def test_a_refused_bind_leaves_no_file_and_no_name(rig, claude):
    holder = rig.shim(name=NAME, global_=True)
    first = binding(rig)
    said = join_now(claude)
    assert said.state == joined.REFUSED and said.reason
    assert binding(rig) is first
    key = claimfile.joined_key(*claude)
    assert wait_until(lambda: all_let_go(key), timeout=PROC_WAIT_S)
    holder.stop()


def test_a_late_bind_leaves_no_file_and_no_name(rig, claude):
    """The handler's wait runs out before the adapter's word: it says comms didn't
    answer, and the adapter, finding the address closed, lets the name go."""
    started = []

    def late(spec, env):
        timer = threading.Timer(1.0, lambda: started.append(
            joined.start_adapter(spec, env)))
        timer.start()

    said = join_now(claude, wait_s=0.3, start=late)
    assert said.state == joined.NO_ANSWER
    key = claimfile.joined_key(*claude)
    assert wait_until(lambda: started, timeout=PROC_WAIT_S)
    assert wait_until(lambda: all_let_go(key) and binding(rig) is None,
                      timeout=PROC_WAIT_S)


def test_two_joins_at_once_leave_one(rig, claude):
    said = []
    threads = [threading.Thread(target=lambda: said.append(join_now(claude)))
               for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(PROC_WAIT_S * 2)
    assert sorted(s.state for s in said) == [joined.ALREADY, joined.JOINED]
    assert binding(rig) is not None
    assert claimfile.is_joined(claimfile.read(claimfile.joined_key(*claude)))


def hold_lock(path):
    """A process that holds the lock file `path` until killed, as an adapter still
    binding does."""
    code = ("import sys, time; from moxi import files\n"
            "with files.lock(sys.argv[1], timeout_s=0):\n"
            "    print('held', flush=True); time.sleep(600)\n")
    proc = subprocess.Popen([sys.executable, "-c", code, str(path)],
                            stdout=subprocess.PIPE, text=True)
    assert proc.stdout.readline().strip() == "held"
    return proc


def test_a_retry_while_the_first_still_binds_starts_no_second_adapter(rig, claude):
    key = claimfile.joined_key(*claude)
    first = hold_lock(respawn.lock_path(key))
    starts = []
    try:
        said = join_now(claude, start=lambda spec, env: starts.append(spec))
    finally:
        first.kill()
        first.wait(PROC_WAIT_S)
    assert said.state == joined.AT_WORK and starts == []
    assert claimfile.read(key) is None and binding(rig) is None


def test_an_adapter_that_finds_its_lock_held_says_starting_and_touches_nothing(
        rig, claude):
    key = claimfile.joined_key(*claude)
    first = hold_lock(respawn.lock_path(key))
    try:
        post = joined.WordPost(time.monotonic() + PROC_WAIT_S).open()
        spec = {"key": key, "pid": claude[0], "start": claude[1], "word": post.address,
                "session_id": None, "claim": {"name": NAME},
                "joined_with": dict(WITH)}
        joined.start_adapter(spec, dict(os.environ))
        assert post.wait() == (word.STARTING, "")
    finally:
        first.kill()
        first.wait(PROC_WAIT_S)
    assert claimfile.read(key) is None and binding(rig) is None
    assert not (session.sessions_dir() / key).exists()


class KillingPost(joined.WordPost):
    """A handler's address that kills the adapter when its word comes, before it is
    taken."""

    def _call(self, conn, method, params):
        os.kill(conn.peer.pid, getattr(signal, "SIGKILL", signal.SIGTERM))
        return {"taken": False}


def test_an_adapter_killed_before_its_word_was_taken_leaves_no_name(rig, claude):
    key = claimfile.joined_key(*claude)
    post = KillingPost(time.monotonic() + PROC_WAIT_S).open()
    spec = {"key": key, "pid": claude[0], "start": claude[1], "word": post.address,
            "session_id": None, "claim": {"name": NAME}, "joined_with": dict(WITH)}
    joined.start_adapter(spec, dict(os.environ))
    assert wait_until(lambda: claimfile.is_pending(claimfile.read(key))
                      and not files.lock_held(respawn.lock_path(key)),
                      timeout=PROC_WAIT_S), "it died after its claim"
    post.close()
    assert wait_until(lambda: binding(rig) is None, timeout=PROC_WAIT_S)
    record = claimfile.read(key)
    assert claimfile.held_identity(record) is None
    assert key not in dict(claimfile.gone_records()), "nothing replaces it"
    assert respawn.sweep_pending() == [key]
    assert join_now(claude).state == joined.JOINED, "a join after it starts clean"


# ------------------------------------------------------------------ leave
#
# The leave is answered only inside the session, and the handler runs in the session's
# endpoint, a child of `claude`: here this process stands in for `claude` itself.


@pytest.fixture
def own_claude():
    """This process as the session's `claude`: `(pid, start)`. Its adapter is let go
    after the test."""
    found = (os.getpid(), DEFAULT_PROC.start_time(os.getpid()))
    yield found
    joined.leave(harness_pid=found[0], harness_start=found[1], wait_s=PROC_WAIT_S)

def adapter_pid(key) -> int:
    """The pid of the adapter that holds the session's lock, as the lock file names it."""
    text = respawn.lock_path(key).read_text().split()
    return int(text[0])


def leave_now(claude, **kw):
    pid, start = claude
    kw.setdefault("wait_s", PROC_WAIT_S)
    return joined.leave(harness_pid=pid, harness_start=start, **kw)


def test_leave_frees_the_name_and_a_join_right_after_starts_clean(rig, own_claude):
    claude = own_claude
    assert join_now(claude).state == joined.JOINED
    key = claimfile.joined_key(*claude)
    assert leave_now(claude) == joined.Answer(joined.LEFT, NAME)
    assert all_let_go(key), "the leave waits until the adapter has let go"
    assert wait_until(lambda: binding(rig) is None, timeout=PROC_WAIT_S)
    assert join_now(claude).state == joined.JOINED
    assert binding(rig) is not None


def test_leave_when_not_joined_changes_nothing(rig, own_claude):
    claude = own_claude
    assert leave_now(claude).state == joined.NOT_JOINED


def test_leave_after_the_adapter_is_gone_removes_the_claim_itself(rig, own_claude):
    claude = own_claude
    assert join_now(claude).state == joined.JOINED
    key = claimfile.joined_key(*claude)
    os.kill(adapter_pid(key), getattr(signal, "SIGKILL", signal.SIGTERM))
    assert wait_until(lambda: not files.lock_held(respawn.lock_path(key)),
                      timeout=PROC_WAIT_S)
    assert claimfile.is_joined(claimfile.read(key)), "a killed adapter keeps its claim"
    assert leave_now(claude).state == joined.LEFT
    assert claimfile.read(key) is None
    assert key not in dict(claimfile.gone_records()), "no respawn brings it back"


# ------------------------------------------------------------------ the daemon's respawn

def test_a_killed_adapter_is_replaced_at_once_from_its_claim_without_claudes_env(
        rig, claude, monkeypatch):
    """The daemon sees the dropped connection and starts a new adapter from the claim
    file and its own environment, scrubbed, which names another session: the new one
    binds the same name for the same `claude`, with the same folder, directors and
    steering, and no prompt. Where launched sessions' wrappers replace their own
    adapters (Windows) it is the same."""
    from moxi_comms.claimhold import CLAIM_SOCKET_ENV
    from moxi_comms.constants import NAME_ENV

    def no_read(*_args):
        raise AssertionError("claude's environment is never read for a joined claim")

    monkeypatch.setattr(respawn, "session_env", no_read)
    rig.daemon.respawner = respawn.Respawner(rig.daemon._stop, systemd_run=None,
                                             wrapper_replaces=True)
    work = os.path.abspath(os.getcwd())
    said = join_now(claude, directors=["lead"], steered_by="lead", lead="lead",
                    work_dir=work, env={**os.environ, joined.CONFIG_DIR_ENV: "/cfg"})
    assert said.state == joined.JOINED
    key = claimfile.joined_key(*claude)
    first = binding(rig)
    before = claimfile.read(key)
    monkeypatch.setenv(NAME_ENV, "someone-else")
    monkeypatch.setenv(CLAIM_SOCKET_ENV, str(paths.claim_socket("someone-else")))
    monkeypatch.setenv(joined.CONFIG_DIR_ENV, "/other")
    old = adapter_pid(key)
    os.kill(old, getattr(signal, "SIGKILL", signal.SIGTERM))
    assert wait_until(lambda: binding(rig) not in (None, first), timeout=PROC_WAIT_S), \
        "bound again with no prompt"
    assert wait_until(lambda: files.lock_held(respawn.lock_path(key))
                      and adapter_pid(key) != old, timeout=PROC_WAIT_S)
    after = claimfile.read(key)
    assert claimfile.is_joined(after)
    assert [r["pid"] for r in after["roots"]] == [claude[0]], "the same claude"
    assert after["claim"]["directors"] == before["claim"]["directors"]
    assert after["joined_with"] == before["joined_with"]
    assert after["joined_with"]["work_dir"] == work
    assert binding(rig).work_dir == work
    if sys.platform != "win32":
        from moxi import proc as moxi_proc

        env = moxi_proc.process_env(adapter_pid(key)) or {}
        assert env.get(NAME_ENV) == NAME
        assert env.get(CLAIM_SOCKET_ENV) == str(paths.claim_socket(key))
        assert env.get(joined.CONFIG_DIR_ENV) == "/cfg"
        assert env.get("MOXI_COMMS_STEERED_BY") == "lead"


def test_the_respawn_env_is_the_daemons_scrubbed_with_what_the_claim_says(monkeypatch):
    from moxi_comms.claimhold import CLAIM_SOCKET_ENV
    from moxi_comms.constants import NAME_ENV

    record = {"key": "joined-1-2", "claim": {"name": NAME, "directors": ["lead"]},
              "joined_with": {**WITH, "config_dir": None}}
    env = joined.respawn_env(record, base={NAME_ENV: "other", "KEEP": "1",
                                           joined.CONFIG_DIR_ENV: "/theirs",
                                           CLAIM_SOCKET_ENV: "/elsewhere"})
    assert env[NAME_ENV] == NAME and env["KEEP"] == "1"
    assert env[CLAIM_SOCKET_ENV] == str(paths.claim_socket("joined-1-2"))
    assert joined.CONFIG_DIR_ENV not in env, "removed as the claim says"
    assert env["MOXI_COMMS_DIRECTORS"] == "lead"


# ------------------------------------------------------------------ the rest of the done line

def test_a_joined_name_is_listed_by_moxi_comms_agents(rig, claude):
    assert join_now(claude).state == joined.JOINED
    code, out = rig.cli(["agents"])
    assert code == 0
    assert any(line.split()[0] == NAME for line in out.splitlines()), out


def test_a_retry_while_the_first_adapter_still_binds_answers_that_it_is_at_work(
        rig, claude):
    """The first join's wait runs out while its adapter waits on a daemon that hasn't
    answered: a join typed then meets that adapter's lock, starts no second adapter and
    answers that the first is at work. The first lets the name go once it binds late, and
    a join after that starts clean."""
    key = claimfile.joined_key(*claude)
    with rig.daemon._lock:
        first = join_now(claude, wait_s=1.0)
        assert first.state == joined.NO_ANSWER
        assert wait_until(lambda: files.lock_held(respawn.lock_path(key)),
                          timeout=PROC_WAIT_S), "the first adapter is still binding"
        starts = []
        again = join_now(claude, wait_s=1.0, start=lambda spec, env: starts.append(spec))
        assert again.state == joined.AT_WORK and starts == []
    assert wait_until(lambda: all_let_go(key), timeout=PROC_WAIT_S)
    assert wait_until(lambda: binding(rig) is None, timeout=PROC_WAIT_S)
    assert join_now(claude).state == joined.JOINED
