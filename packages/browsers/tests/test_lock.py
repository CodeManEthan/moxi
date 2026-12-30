"""A profile's mutex, its open record and the recovery of an open left behind."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import threading
import time

import pytest
from moxi import proc

from moxi_browsers import audit, doctor, lock, places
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
def start():
    """Starts Python on some code with arguments and `told` on its stdin, waits for the
    line the code prints once it is ready, and returns the process that runs the code, by
    the pid it prints itself: on Windows a venv's python.exe starts the real one as its
    child, so the pid started here can be another. Ends every one and all below it after
    the test."""
    started, found = [], []

    def run(code, *args, told=""):
        child = subprocess.Popen([sys.executable, "-c", code, *map(str, args)],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        started.append((child, proc.identity(child.pid)))
        child.stdin.write(f"{told}\n")
        child.stdin.flush()
        running = proc.identity(int(child.stdout.readline()))
        found.append(running)
        return running

    yield run
    for child, top in started:
        if top is not None:
            proc.end_tree(top, reap=False)
        child.wait(timeout=10)
        child.stdin.close()
        child.stdout.close()
    for running in found:
        proc.end_tree(running)
        assert not proc.alive(running)


SLEEPS = "import os, time\nprint(os.getpid(), flush=True)\ntime.sleep(60)\n"
HOLDS_A_MUTEX = """import os, sys, time
from moxi import files
with files.lock(sys.argv[1]):
    print(os.getpid(), flush=True)
    time.sleep(60)
"""
#: Holds open the file its stdin names, which neither its arguments nor its working folder do.
HOLDS_A_FILE = """import os, sys, time
with open(sys.stdin.readline().strip()) as fh:
    print(os.getpid(), flush=True)
    time.sleep(60)
"""


def test_a_mutex_held_past_the_bound_names_its_holder(account_places, start):
    path = lock.mutex_path(account_places, "work")
    path.parent.mkdir(parents=True, exist_ok=True)
    child = start(HOLDS_A_MUTEX, path)
    began = time.monotonic()
    with pytest.raises(lock.Busy) as caught, lock.profile_mutex(account_places, "work",
                                                                timeout_s=0.3):
        pass
    assert f"pid {child.pid} " in str(caught.value)
    assert time.monotonic() - began < 5


def test_two_threads_of_one_process_take_a_mutex_in_turn(account_places):
    taken = threading.Event()
    let_go = threading.Event()
    order = []

    def first():
        with lock.audit_mutex(account_places):
            order.append("first")
            taken.set()
            let_go.wait(5)

    one = threading.Thread(target=first)
    one.start()
    try:
        assert taken.wait(5)
        with pytest.raises(lock.Busy, match="another thread of this process"):
            with lock.audit_mutex(account_places, timeout_s=0.1):
                pass
        threading.Timer(0.2, let_go.set).start()
        with lock.audit_mutex(account_places, timeout_s=5):
            order.append("second")
    finally:
        let_go.set()
        one.join(5)
    assert order == ["first", "second"]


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


def test_the_doctors_locks_row_judges_an_open_as_a_recovery_does(account_places, store,
                                                                monkeypatch, doctor_terminal):
    from moxi_browsers import requests

    agent = Owner(kind="agent", session="s1", comms="agent-a", session_proc=me())
    monkeypatch.setattr(requests, "reach", lambda: (False, "why"))

    def row():
        return doctor.check_locks(account_places, None)

    for rec in (record(phase="opening", command=me()), record(phase="closing", command=me()),
                record(owner=agent, supervisor=me()),
                record(owner=Owner(kind="person"), browser=me())):
        put(account_places, rec)
        assert row().state == "ok" and f"work ({rec.phase}, " in row().detail
        with pytest.raises(lock.Refused) as caught:
            lock.recover(account_places, "work", store, AGENT)
        assert caught.value.kind == lock.BUSY
    put(account_places, record(owner=agent, supervisor=reused(), browser=me()))
    with pytest.raises(lock.Refused) as caught:
        lock.recover(account_places, "work", store, AGENT)
    assert caught.value.kind == lock.NEEDS_CLOSE
    assert (row().state, row().detail) == ("warn", caught.value.reason)
    close_problem = ("An agent's browser is still running while its session or supervisor "
                     "is gone, so the profile can't open until the browser closes")
    close = ("Close it first: moxi browsers close work. The agent session that owns the "
             "open can close it directly if it is still running. For a close from outside "
             f"that session, {doctor.PERSON_RUNS}")
    assert (row().problem, row().fix_words, row().fix_command) == (close_problem, close, None)
    assert doctor_terminal(row()).endswith(f"  fix: {close}")
    monkeypatch.setattr(requests, "reach", lambda: (True, "why"))
    ask_close = f"{close}; {doctor.AGENT_ASKS}"
    assert (row().problem, row().fix_words, row().fix_command) == (
        close_problem, ask_close, None)
    assert doctor_terminal(row()).endswith(f"  fix: {ask_close}")
    path = lock.record_path(account_places, "work")
    path.write_text("{", encoding="utf-8")
    damaged = lock.examine(account_places, "work")[1]
    assert (row().problem, row().fix_words, row().fix_command) == (
        "A profile's open record is damaged, so its next open is refused",
        "L" + damaged.fix[1:], None)
    left = ("A profile's open was left behind, and its next open recovers it",
            "Nothing needs doing for work: its next open recovers it", None)
    for rec in (record(phase="opening"), record(browser=reused())):
        put(account_places, rec)
        assert row().state == "warn" and "left behind" in row().detail
        assert (row().problem, row().fix_words, row().fix_command) == left
        assert lock.recover(account_places, "work", store, AGENT).generation == "g1"
    assert row().state == "off"
    put(account_places, record(phase="opening"))
    lock.record_path(account_places, "home").write_text("{", encoding="utf-8")
    damaged = lock.examine(account_places, "home")[1]
    look = f"L{damaged.fix[1:]}"
    assert (row().problem, row().fix_words, row().fix_command) == (
        "Profiles have damaged open records and opens left behind",
        f"{look}; n{left[1][1:]}", None)

    denied_dir = lock.record_path(account_places, "denied")
    denied_dir.write_text("{}", encoding="utf-8")
    real = lock.examine

    def examine(found, name):
        if name == "denied":
            raise PermissionError("no")
        return real(found, name)

    monkeypatch.setattr(lock, "examine", examine)
    put(account_places, record(owner=agent, supervisor=reused(), browser=me()))
    access = f"Restore this account's access to {denied_dir}"
    mixed = f"{access}; {damaged.fix}; c{ask_close[1:]}"
    assert (row().problem, row().fix_words, row().fix_command) == (
        "Profiles have unreadable open records, damaged open records and browsers still "
        "running without live owners", mixed, None)
    assert doctor_terminal(row()).endswith(f"  fix: {mixed}")
    path.unlink()
    lock.record_path(account_places, "home").unlink()
    assert (row().problem, row().fix_words, row().fix_command) == (
        "A profile's open record can't be read, so whether it is open is not known",
        access, None)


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


def test_a_recorded_process_still_running_is_ended(account_places, store, start):
    child = start(SLEEPS)
    put(account_places, record(supervisor=child))
    got = lock.recover(account_places, "work", store, AGENT)
    assert got.ended == (str(child.pid),)
    assert not proc.alive(child)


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


@POSIX
def test_a_lock_whose_live_owner_uses_the_store_is_busy(account_places, store, start):
    (store / "Local State").write_text("{}", encoding="utf-8")
    child = start(HOLDS_A_FILE, told=store / "Local State")
    os.symlink(f"{socket.gethostname()}-{child.pid}", store / "SingletonLock")
    with pytest.raises(lock.Refused, match=f"pid {child.pid} holds the lock") as caught:
        lock.recover(account_places, "work", store, AGENT)
    assert caught.value.kind == lock.BUSY
    assert os.path.lexists(store / "SingletonLock") and proc.alive(child)


def relink(store, monkeypatch, *, times):
    """Has the store's lock change to another ended pid's each of the first `times` times
    its owner is checked. Returns the locks checked, in order."""
    path, checked = store / "SingletonLock", []
    os.symlink(f"{socket.gethostname()}-{2**22 + 1}", path)
    real = lock._lock_owner_ended

    def check(place, target, inspect):
        real(place, target, inspect)
        checked.append(target)
        if len(checked) <= times:
            path.unlink()
            os.symlink(f"{socket.gethostname()}-{2**22 + 1 + len(checked)}", path)

    monkeypatch.setattr(lock, "_lock_owner_ended", check)
    return checked


@POSIX
def test_a_lock_that_changes_while_it_is_read_is_read_again(account_places, store,
                                                            monkeypatch):
    checked = relink(store, monkeypatch, times=1)
    found = lock.recover(account_places, "work", store, AGENT)
    assert found.removed == ("SingletonLock",)
    assert [one.rpartition("-")[2] for one in checked] == [str(2**22 + 1), str(2**22 + 2)]


@POSIX
def test_a_lock_that_keeps_changing_is_uncertain_and_stays(account_places, store,
                                                           monkeypatch):
    monkeypatch.setattr(lock, "CLEANUP_S", 0.0)
    relink(store, monkeypatch, times=1000)
    with pytest.raises(lock.Refused, match="kept changing") as caught:
        lock.recover(account_places, "work", store, AGENT)
    assert caught.value.kind == lock.UNCERTAIN
    assert os.path.lexists(store / "SingletonLock")


def test_a_process_using_the_store_outside_moxi_refuses(account_places, store, start):
    start(SLEEPS, f"--user-data-dir={store}")
    with pytest.raises(lock.Refused, match=r"in use outside Moxi: pid \d+ ") as caught:
        lock.recover(account_places, "work", store, AGENT)
    assert caught.value.kind == lock.BUSY


def test_windows_lockfile_free_passes_and_busy_with_no_user_is_uncertain(
        account_places, store, monkeypatch):
    monkeypatch.setattr(lock, "_WINDOWS", True)
    (store / lock.WINDOWS_LOCKFILE).write_text("", encoding="utf-8")
    monkeypatch.setattr(lock, "_open_exclusive", lambda path: 0)
    assert lock.recover(account_places, "work", store, AGENT).did_nothing
    assert (store / lock.WINDOWS_LOCKFILE).exists()
    monkeypatch.setattr(lock, "_open_exclusive", lambda path: lock.ERROR_SHARING_VIOLATION)
    with pytest.raises(lock.Refused, match="no process found") as caught:
        lock.recover(account_places, "work", store, AGENT)
    assert caught.value.kind == lock.UNCERTAIN


def test_windows_lockfile_probe_reads_its_errors(account_places, store, monkeypatch):
    monkeypatch.setattr(lock, "_WINDOWS", True)
    monkeypatch.setattr(lock, "_open_exclusive", lambda path: lock.ERROR_FILE_NOT_FOUND)
    assert lock.recover(account_places, "work", store, AGENT).did_nothing
    monkeypatch.setattr(lock, "_open_exclusive", lambda path: 1450)
    with pytest.raises(lock.Refused, match="Windows error 1450") as caught:
        lock.recover(account_places, "work", store, AGENT)
    assert caught.value.kind == lock.UNCERTAIN


@pytest.mark.skipif(sys.platform != "win32", reason="the exclusive open is Windows' own")
def test_the_exclusive_open_finds_a_held_lockfile(store):
    path = store / lock.WINDOWS_LOCKFILE
    assert lock._open_exclusive(path) == lock.ERROR_FILE_NOT_FOUND
    with open(path, "w") as held_fh:
        held_fh.write("x")
        held_fh.flush()
        assert lock._open_exclusive(path) == lock.ERROR_SHARING_VIOLATION
    assert lock._open_exclusive(path) == 0
    assert path.exists()
