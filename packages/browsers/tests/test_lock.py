"""A profile's mutex, its open record and the recovery of an open left behind."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time

import pytest
from moxi import proc

from moxi_browsers import audit, lock, places
from moxi_browsers.records import Display, OpenRecord, Owner, stamp

POSIX = pytest.mark.skipif(sys.platform == "win32", reason="the store's lock is a link")
AGENT = audit.Who(by="agent-a", session="s1", harness="claude")


@pytest.fixture
def account_places(tmp_path):
    home = tmp_path / "account"
    for name in ("Roaming", "Local"):
        (home / "AppData" / name).mkdir(parents=True)
    return places.of_account(places.Account(home=str(home),
                                            roaming=str(home / "AppData" / "Roaming"),
                                            local=str(home / "AppData" / "Local")))


@pytest.fixture
def store(tmp_path):
    found = tmp_path / "stores" / "work"
    found.mkdir(parents=True)
    return found


def me() -> proc.ProcId:
    return proc.identity(os.getpid())


def reused() -> proc.ProcId:
    """This process's pid with another start time: a pid the system gave again."""
    return proc.ProcId(os.getpid(), 1.0)


def record(generation="g1", phase="live", *, command=None, owner=None, supervisor=None,
           browser=None, display=None) -> OpenRecord:
    owner = owner or Owner(kind="agent", session="s1", harness="claude", comms="agent-a",
                           session_proc=reused())
    now = stamp(time.time())
    return OpenRecord(profile="work", generation=generation, phase=phase,
                      command=command or reused(), owner=owner, opened_at=now,
                      supervisor=supervisor, browser=browser, display=display,
                      live_at="" if phase == "opening" else now)


def put(found, rec):
    with lock.profile_mutex(found, rec.profile):
        lock.publish(found, rec)


@pytest.fixture
def holder(account_places):
    """Starts a process that holds profile work's mutex; ends it after the test."""
    started = []

    def start():
        path = lock.mutex_path(account_places, "work")
        path.parent.mkdir(parents=True, exist_ok=True)
        code = ("import sys, time\nfrom moxi import files\n"
                "with files.lock(sys.argv[1]):\n    print('held', flush=True)\n"
                "    time.sleep(60)\n")
        child = subprocess.Popen([sys.executable, "-c", code, str(path)],
                                 stdout=subprocess.PIPE, text=True)
        started.append(child)
        assert child.stdout.readline().strip() == "held"
        return child

    yield start
    for child in started:
        child.kill()
        child.wait(timeout=10)


def test_a_mutex_held_past_the_bound_names_its_holder(account_places, holder):
    child = holder()
    began = time.monotonic()
    with pytest.raises(lock.Busy) as caught, lock.profile_mutex(account_places, "work",
                                                                timeout_s=0.3):
        pass
    assert f"pid {child.pid}" in str(caught.value)
    assert time.monotonic() - began < 5


def test_mutexes_are_taken_profile_first_and_in_name_order(account_places):
    with lock.audit_mutex(account_places), pytest.raises(lock.OrderError):
        with lock.profile_mutex(account_places, "work"):
            pass
    with lock.profile_mutex(account_places, "b"), pytest.raises(lock.OrderError):
        with lock.profile_mutex(account_places, "a"):
            pass
    with lock.profile_mutexes(account_places, ["b", "a", "b"]), \
            lock.audit_mutex(account_places):
        assert lock.holding("a") and lock.holding("b") and lock.holding()
    assert not (lock.holding("a") or lock.holding())
    assert lock.mutex_path(account_places, "a").exists()


def test_an_open_record_is_written_whole_and_released_by_its_own_generation(account_places):
    rec = record("g1")
    with pytest.raises(RuntimeError):
        lock.publish(account_places, rec)
    put(account_places, rec)
    assert lock.read_open(account_places, "work") == rec
    with lock.profile_mutex(account_places, "work"):
        assert not lock.release(account_places, "work", "g0")
        assert lock.read_open(account_places, "work") == rec
        assert lock.release(account_places, "work", "g1")
    assert lock.read_open(account_places, "work") is None
    assert lock.new_generation() != lock.new_generation()
    leftovers = [p.name for p in lock.record_path(account_places, "x").parent.iterdir()
                 if p.name.endswith(".tmp")]
    assert leftovers == []


def test_a_second_recovery_never_removes_the_first_ones_new_generation(account_places, store):
    put(account_places, record("g1", supervisor=reused(), browser=reused()))
    first = lock.recover(account_places, "work", store, AGENT)
    assert first.generation == "g1" and first.ended == ()
    put(account_places, record("g2", phase="opening", command=me()))
    with pytest.raises(lock.Refused) as caught:
        lock.recover(account_places, "work", store, AGENT)
    assert caught.value.kind == lock.BUSY
    assert lock.read_open(account_places, "work").generation == "g2"
    lines = audit.read_history(account_places).lines
    assert [(one.act, one.detail.get("generation")) for one in lines] == [("recover", "g1")]


def test_a_reused_pid_is_never_taken_for_the_open_or_ended(account_places, store):
    put(account_places, record(supervisor=reused(), browser=reused(),
                               display=Display(provider="x", proc=reused())))
    cleaned = []
    found = lock.recover(account_places, "work", store, AGENT, clean_display=cleaned.append)
    assert found.ended == ()
    assert [one.provider for one in cleaned] == ["x"]
    assert proc.alive(me())


def test_a_healthy_owner_is_busy_and_a_dead_agent_with_a_live_browser_needs_a_close(
        account_places, store):
    put(account_places, record(owner=Owner(kind="agent", session="s1", comms="agent-a",
                                            session_proc=me()), supervisor=me()))
    with pytest.raises(lock.Refused, match="agent-a") as caught:
        lock.recover(account_places, "work", store, AGENT)
    assert caught.value.kind == lock.BUSY
    put(account_places, record(supervisor=reused(), browser=me()))
    with pytest.raises(lock.Refused, match="moxi browsers close work") as caught:
        lock.recover(account_places, "work", store, AGENT)
    assert caught.value.kind == lock.NEEDS_CLOSE
    put(account_places, record(owner=Owner(kind="person"), browser=me()))
    with pytest.raises(lock.Refused, match="the person"):
        lock.recover(account_places, "work", store, AGENT)


def test_a_recorded_process_still_running_is_ended(account_places, store):
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        found = proc.identity(child.pid)
        put(account_places, record(supervisor=found))
        got = lock.recover(account_places, "work", store, AGENT)
        assert got.ended == (str(child.pid),)
        assert child.wait(timeout=10) is not None
    finally:
        child.kill()
        child.wait(timeout=10)


def test_a_damaged_open_record_is_uncertain(account_places, store):
    path = lock.record_path(account_places, "work")
    path.parent.mkdir(parents=True)
    path.write_text("{", encoding="utf-8")
    with pytest.raises(lock.Refused) as caught:
        lock.recover(account_places, "work", store, AGENT)
    assert caught.value.kind == lock.UNCERTAIN
    assert path.exists()


@POSIX
def test_a_crashed_browsers_lock_links_go_and_their_targets_stay(account_places, store,
                                                                  tmp_path):
    target_dir = tmp_path / "chrome-socket-dir"
    target_dir.mkdir()
    (target_dir / "SingletonSocket").write_text("", encoding="utf-8")
    os.symlink(f"{socket.gethostname()}-{2**22 + 12345}", store / "SingletonLock")
    os.symlink("1234567890", store / "SingletonCookie")
    os.symlink(target_dir / "SingletonSocket", store / "SingletonSocket")
    found = lock.recover(account_places, "work", store, AGENT)
    assert found.removed == lock.SINGLETON_NAMES
    assert not any(os.path.lexists(store / name) for name in lock.SINGLETON_NAMES)
    assert (target_dir / "SingletonSocket").exists()
    assert audit.read_history(account_places).lines[-1].act == "recover"


@POSIX
def test_a_lock_naming_a_reused_pid_is_stale(account_places, store):
    os.symlink(f"{socket.gethostname()}-{os.getpid()}", store / "SingletonLock")
    assert lock.recover(account_places, "work", store, AGENT).removed == ("SingletonLock",)


@POSIX
@pytest.mark.parametrize(("target", "words"), [("elsewhere-4242", "elsewhere"),
                                               ("no-pid-here", "no host and pid")])
def test_a_lock_of_another_host_or_of_no_shape_is_uncertain(account_places, store, target,
                                                            words):
    os.symlink(target, store / "SingletonLock")
    with pytest.raises(lock.Refused, match=words) as caught:
        lock.recover(account_places, "work", store, AGENT)
    assert caught.value.kind == lock.UNCERTAIN
    assert os.path.lexists(store / "SingletonLock")


def test_a_process_using_the_store_outside_moxi_refuses(account_places, store):
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)",
                              f"--user-data-dir={store}"])
    try:
        with pytest.raises(lock.Refused, match=f"pid {child.pid}") as caught:
            lock.recover(account_places, "work", store, AGENT)
        assert caught.value.kind == lock.BUSY
    finally:
        child.kill()
        child.wait(timeout=10)


def test_windows_lockfile_free_passes_and_busy_with_no_user_is_uncertain(
        account_places, store, monkeypatch):
    monkeypatch.setattr(lock, "_WINDOWS", True)
    (store / lock.WINDOWS_LOCKFILE).write_text("", encoding="utf-8")
    assert lock.recover(account_places, "work", store, AGENT).did_nothing
    assert (store / lock.WINDOWS_LOCKFILE).exists()
    real_open = os.open

    def sharing_violation(path, flags, *args):
        if str(path).endswith(lock.WINDOWS_LOCKFILE):
            raise PermissionError(13, "sharing violation")
        return real_open(path, flags, *args)

    monkeypatch.setattr(lock.os, "open", sharing_violation)
    with pytest.raises(lock.Refused, match="no process found") as caught:
        lock.recover(account_places, "work", store, AGENT)
    assert caught.value.kind == lock.UNCERTAIN
