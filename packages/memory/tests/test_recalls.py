"""The recall folder: the earlier recalls' log, read only (its lines, the forks and
headless agents it names), and a key's lock held in turn by threads of one process."""

import json
import threading
from types import SimpleNamespace

import pytest
from moxi import files

from moxi_memory import recalls

SESSION = "0190b000-0000-7000-8000-000000000001"
OTHER = "0190b000-0000-7000-8000-000000000002"


def write_log(session_id, *lines):
    path = recalls.log_path(session_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")


def test_a_session_id_that_cant_name_a_file_is_refused():
    for bad in ("../x", "", "a/b", ".hidden"):
        assert not recalls.is_safe(bad)
        with pytest.raises(ValueError):
            recalls.log_path(bad)
        with pytest.raises(ValueError), recalls.session_lock(bad):
            pass


def test_the_recall_dir_keeps_the_name_earlier_versions_gave_it():
    assert recalls.recall_dir().name == "subconscious"
    assert recalls.log_path(SESSION).parent == recalls.recall_dir() / recalls.LOG


def test_a_line_that_does_not_read_is_skipped():
    path = recalls.log_path(SESSION)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('{"recall": "r1", "state": "back"}\nnot json\n[1]\n')
    assert [line["recall"] for line in recalls.read_lines(SESSION)] == ["r1"]


def test_with_no_log_there_is_nothing_to_read():
    assert recalls.read_lines(SESSION) == [] and recalls.logged_sessions() == []
    assert recalls.fork_ids() == frozenset() and recalls.headless_sessions() == frozenset()


def test_every_sessions_lines_are_read_and_their_forks_and_agents_named():
    write_log(SESSION, {"recall": "r1", "state": "back", "harness": "claude", "fork": "a-1"},
              {"recall": "r2", "state": "lost", "harness": "claude"})
    write_log(OTHER, {"recall": "c1", "state": "open", "harness": "claude",
                      "headless_session": "s-1"})
    assert recalls.logged_sessions() == sorted([SESSION, OTHER])
    assert sorted(line["recall"] for line in recalls.all_lines()) == ["c1", "r1", "r2"]
    assert recalls.fork_ids() == frozenset({("claude", "a-1")})
    assert recalls.headless_sessions() == frozenset({("claude", "s-1")})


def test_threads_of_one_process_take_a_keys_lock_in_turn():
    inside, most = [0], [0]
    guard = threading.Lock()

    def hold():
        with recalls.session_lock(SESSION):
            with guard:
                inside[0] += 1
                most[0] = max(most[0], inside[0])
            threading.Event().wait(0.01)
            with guard:
                inside[0] -= 1

    threads = [threading.Thread(target=hold) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert most[0] == 1


def test_a_keys_lock_waits_again_when_a_timed_acquire_returns_early(monkeypatch):
    """The lock asks again for the time left when its first timed acquire gives up with half the
    budget left. The clock is the test's own, so no sleep's precision decides it."""
    now_s = [100.0]
    timeouts = []

    class EarlyGate:
        def acquire(self, *, timeout):
            timeouts.append(timeout)
            now_s[0] += timeout / 2 if len(timeouts) == 1 else timeout
            return False

    path = recalls.recall_dir() / recalls.LOCKS / f"{SESSION}.lock"
    monkeypatch.setattr(recalls, "time", SimpleNamespace(monotonic=lambda: now_s[0]))
    monkeypatch.setitem(recalls._thread_locks, str(path), EarlyGate())
    with pytest.raises(files.LockTimeout), recalls.session_lock(SESSION, timeout_s=0.2):
        pass
    assert timeouts == pytest.approx([0.2, 0.1])
    assert now_s[0] == pytest.approx(100.2)
