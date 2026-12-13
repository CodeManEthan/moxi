"""usage's end-of-run guard on its real roots leaves out the stores this machine's running
usage writes during a run, and only those."""

from __future__ import annotations

import os
from pathlib import Path

import conftest

from moxi import files


def _state():
    """usage's real state directory, the one guarded root the stores are in."""
    (state,) = {store.parent for store in conftest.LIVE}
    assert state in conftest.GUARDED
    return state


def test_the_stores_usage_writes_while_it_runs_are_left_out():
    state = _state()
    for name in ("readings.db", "readings.db-wal", "readings.db-shm", "index.db", "index.lock",
                 "restart-point.json", "marks", "ceiling", "runs.jsonl", "runs.jsonl.1",
                 "runs.jsonl.lock", "doctor.json", "doctor.json.lock", "logs",
                 "notices.lock"):
        assert state / name in conftest.LIVE, name
    assert conftest._live(os.fspath(state / "readings.db-wal"))
    assert conftest._live(os.fspath(state / "marks" / "claude-s1.json"))
    assert conftest._live(os.fspath(state / "ceiling" / "s1" / "a1" / "warn-250000"))
    assert conftest._live(os.fspath(state / "logs" / "notice.log"))


def test_any_other_file_under_the_real_roots_is_still_listed():
    state = _state()
    assert not conftest._live(os.fspath(state / "readings.dbx"))
    assert not conftest._live(os.fspath(state / "something-new.json"))
    for root in conftest.GUARDED:
        if root != state:
            assert not any(root == store or root in store.parents for store in conftest.LIVE)


def test_the_end_check_leaves_live_changes_out(monkeypatch, tmp_path):
    state = _state()
    scratch = Path(os.path.realpath(tmp_path / "state"))
    scratch.mkdir()
    live = [scratch / path.relative_to(state) for path in conftest.LIVE]
    monkeypatch.setattr(conftest, "GUARDED", [scratch])
    monkeypatch.setattr(conftest, "LIVE", live)

    files_to_change = []
    new_live = [scratch / name for name in ("runs.jsonl", "runs.jsonl.1", "runs.jsonl.lock",
                                             "doctor.json", "doctor.json.lock", "logs",
                                             "notices.lock")]
    for path in dict.fromkeys([*live, *new_live]):
        if path.name in {"ceiling", "logs", "marks", "stop"}:
            path = path / "entry"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("before", encoding="utf-8")
        files_to_change.append(path)
    other = scratch / "something-new.json"
    other.write_text("before", encoding="utf-8")
    before = conftest._listing()

    for path in [*files_to_change, other]:
        os.utime(path, ns=(10_000_000_000, 10_000_000_000))
    after = conftest._listing()
    changed = {path for path in set(before) | set(after) if before.get(path) != after.get(path)}

    assert changed == {os.fspath(other)}
    conftest.VIOLATIONS.clear()


def test_the_audit_hook_still_catches_writes_to_live_paths(monkeypatch, tmp_path):
    scratch = Path(os.path.realpath(tmp_path / "state"))
    scratch.mkdir()
    runs = scratch / "runs.jsonl"
    notice = scratch / "notices.lock"
    logs = scratch / "logs"
    monkeypatch.setattr(conftest, "GUARDED", [scratch])
    monkeypatch.setattr(conftest, "LIVE", [runs, notice, logs])

    runs.write_text("{}\n", encoding="utf-8")
    notice.write_text("", encoding="utf-8")
    logs.mkdir()

    assert any(os.fspath(runs) in violation for violation in conftest.VIOLATIONS)
    assert any(os.fspath(notice) in violation for violation in conftest.VIOLATIONS)
    assert any(os.fspath(logs) in violation for violation in conftest.VIOLATIONS)
    conftest.VIOLATIONS.clear()


def test_core_state_file_writers_leave_their_locks_beside_them(tmp_path):
    doctor = tmp_path / "doctor.json"
    files.update(doctor, lambda _old: b"{}")
    assert tmp_path / "doctor.json.lock" in tmp_path.iterdir()

    runs = tmp_path / "runs.jsonl"
    runs.write_bytes(b"x" * 16)
    files.append_record(runs, {"x": 1}, max_bytes=20)
    assert tmp_path / "runs.jsonl.lock" in tmp_path.iterdir()
