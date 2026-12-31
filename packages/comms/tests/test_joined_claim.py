"""A `claude` session nobody launched joins comms (`adapters.joined`).

Its claim: keyed by the pid and start time of `claude`, written pending, and joined only
once a handler has taken the adapter's word `bound`. Every reader of claims passes over
a pending one, and the daemon's sweep removes one whose adapter's lock nobody holds.
"""

from __future__ import annotations

import os
import threading

from moxi import files
from moxi_comms import claimfile, paths
from moxi_comms.adapters import joined, respawn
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
