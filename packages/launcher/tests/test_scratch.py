"""Owned scratch folders: marker validation, D0-D6 checks, trash log retry, timer,
CLI verbs (`scratch list` / `scratch remove`), doctor row and settings."""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from importlib import metadata
from pathlib import Path

import pytest
from moxi import config, files, owned, proc, units
from moxi import exit as codes
from moxi.terminal import pasted_line
from moxi_dev.testing import assert_no_raw_times, time_settings

from moxi_launcher import cli, doctor, module, queue_store, scratch, settings, store, tick, waiter, watch

#: Base UTC timestamp for deterministic age checks (well in the future relative to real
#: test file creation times so default ctime/mtime are older than `NOW` unless explicitly
#: set near `NOW`).
NOW = datetime(2035, 6, 15, 12, 0, 0, tzinfo=timezone.utc).timestamp()

#: Subprocess helper that prints `up <pid>` and waits until killed.
_WAITER_CODE = "import os, time; print('up', os.getpid(), flush=True); time.sleep(60)"
#: Subprocess helper that opens a file read-write and waits.
_HOLDER_CODE = (
    "import os, sys, time; "
    "fh = open(sys.stdin.readline().strip(), 'w'); "
    "print('up', os.getpid(), flush=True); time.sleep(60)"
)
#: Subprocess helper that memory-maps a file (closing the fd on POSIX so only the map
#: holds the path) and waits.
_MAPPER_CODE = (
    "import mmap, os, sys, time; "
    "path = sys.stdin.readline().strip(); "
    "fh = open(path, 'rb'); "
    "mm = mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ); "
    "fh.close() if sys.platform != 'win32' else None; "
    "print('up', os.getpid(), flush=True); time.sleep(60)"
)


def _stamp(epoch_s: float) -> str:
    return store.stamp(datetime.fromtimestamp(epoch_s, timezone.utc))


def _dead_pid() -> tuple[int, float]:
    """A pid and create_time for a process that has already exited."""
    done = subprocess.Popen([sys.executable, "-c", "pass"])
    pid = done.pid
    done.wait(timeout=30)
    return pid, time.time() - 3600.0


def _start_subproc(argv: list[str], *, stdin_line: str | None = None,
                   **how) -> tuple[subprocess.Popen, int, float]:
    process = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               text=True, **how)
    if stdin_line is not None:
        assert process.stdin is not None
        process.stdin.write(stdin_line + "\n")
        process.stdin.flush()
    assert process.stdout is not None
    said, pid_text = process.stdout.readline().split()
    assert said == "up"
    pid = int(pid_text)
    ident = proc.identity(pid)
    assert ident is not None
    return process, pid, ident.started


def _stop_subproc(process: subprocess.Popen) -> None:
    process.kill()
    process.communicate(timeout=30)


def _init_store() -> sqlite3.Connection:
    return store.connect()


def _add_job(conn: sqlite3.Connection, job_id: str, *, state: str = "done",
             created_s: float = NOW - 5 * 86400, ended_s: float | None = None,
             runs: list[dict] | None = None) -> queue_store.Job:
    job = queue_store.add(conn, job_id=job_id, by="tester", work="build", harness="codex",
                          chain=job_id, notify=None, cwd="/work", brief="do work",
                          settings={}, at=_stamp(created_s))
    if state != "waiting" or runs is not None:
        when = _stamp(ended_s if ended_s is not None else created_s + 60)
        cols: dict = {"state": state}
        if runs is not None:
            cols["runs"] = runs
        job = queue_store.update(conn, job.seq, at=when, **cols)
    return job


def _add_launch(conn: sqlite3.Connection, request_id: str, *, state: str = "first-sent",
                target: str = "headless", created_s: float = NOW - 5 * 86400,
                updated_s: float | None = None, pid: int | None = None,
                pid_started: float | None = None, endpoint: str | None = None,
                identity: str | None = "coder", preset_name: str | None = None,
                values: dict | None = None, ended_event_s: float | None = None
                ) -> store.LaunchRow:
    created = _stamp(created_s)
    store.insert(conn, request_id=request_id, by="tester", harness="codex",
                 target=target, cwd="/work", values=values or {}, argv=["codex"], env={},
                 posture="", identity=identity, preset_name=preset_name, at=created)
    upd = _stamp(updated_s if updated_s is not None else created_s)
    with store.writing(conn):
        conn.execute(
            "UPDATE launches SET state = ?, pid = ?, pid_started = ?, endpoint = ?, "
            "updated_at = ? WHERE request_id = ?",
            (state, pid, pid_started, endpoint, upd, request_id))
    if ended_event_s is not None:
        ev_at = _stamp(ended_event_s)
        store.add_event(conn, waiter.ENDED, {"status": 0, "at": ev_at},
                        request_id=request_id, at=ev_at)
    row = store.get(conn, request_id)
    assert row is not None
    return row


def _make_job_dir(job: queue_store.Job, *, made_s: float = NOW - 4 * 86400,
                  marker_host: str | None = None, name_override: str | None = None) -> Path:
    dir_name = name_override or scratch.job_dir_name(job.seq, job.created_at)
    place = scratch.scratch_root() / dir_name
    place.mkdir(parents=True, exist_ok=True)
    marker = {
        "kind": scratch.KIND_JOB,
        "seq": job.seq,
        "job_id": job.job_id,
        "created_at": job.created_at,
        "name": dir_name,
        "host": scratch.host() if marker_host is None else marker_host,
        "made_at": _stamp(made_s),
    }
    (place / scratch.MARKER_NAME).write_text(json.dumps(marker) + "\n", encoding="utf-8")
    return place


def _make_launch_dir(request_id: str, *, made_s: float = NOW - 4 * 86400,
                     marker_host: str | None = None,
                     name_override: str | None = None) -> Path:
    dir_name = name_override or scratch.launch_dir_name(request_id)
    place = scratch.scratch_root() / dir_name
    place.mkdir(parents=True, exist_ok=True)
    marker = {
        "kind": scratch.KIND_LAUNCH,
        "request_id": request_id,
        "name": dir_name,
        "host": scratch.host() if marker_host is None else marker_host,
        "made_at": _stamp(made_s),
    }
    (place / scratch.MARKER_NAME).write_text(json.dumps(marker) + "\n", encoding="utf-8")
    return place


def _link_or_skip(link: Path, target: Path, *, is_dir: bool = True) -> None:
    try:
        link.symlink_to(target, target_is_directory=is_dir)
    except OSError as exc:
        pytest.skip(f"this account can't make a symlink: {exc}")


def _on_another_device(found: os.stat_result) -> os.stat_result:
    fields = list(found)
    fields[2] = found.st_dev + 1
    shown = set(os.stat_result.__match_args__)
    return os.stat_result(fields, {name: getattr(found, name) for name in dir(found)
                                   if name.startswith("st_") and name not in shown})


# -- settings and timer ------------------------------------------------------------------


def test_scratch_settings_defaults_and_clamping():
    found = scratch.read_settings()
    assert found == scratch.Settings(enabled=True, keep_days=3, done_keep_days=0,
                                     quiet_hours=1)
    clamped = scratch.settings_of({
        "scratch.enabled": False,
        "scratch.keep_days": 99,
        "scratch.done_keep_days": -5,
        "scratch.quiet_hours": 0,
    })
    assert clamped == scratch.Settings(enabled=False, keep_days=30, done_keep_days=0,
                                       quiet_hours=1)
    upper = scratch.settings_of({
        "scratch.keep_days": -1,
        "scratch.done_keep_days": 45,
        "scratch.quiet_hours": 100,
    })
    assert upper == scratch.Settings(enabled=True, keep_days=0, done_keep_days=30,
                                     quiet_hours=48)
    # Bools are never accepted as integer settings.
    booled = scratch.settings_of({
        "scratch.keep_days": True,
        "scratch.done_keep_days": False,
        "scratch.quiet_hours": True,
    })
    assert booled == scratch.Settings(enabled=True, keep_days=3, done_keep_days=0,
                                      quiet_hours=1)


def test_scratch_timer_declared_without_switch_and_runs_with_queue_off():
    found = units.declarations("launcher")
    assert "scratch" in found.timers and not found.rejected
    timer = dict(found.timers["scratch"])
    assert timer["command"] == "moxi-launcher-scratch"
    assert timer["every"] == "15m"
    assert "switch" not in timer
    assert units.switched_timers("launcher", "scratch.enabled") == []
    assert dict(watch.declared()["timers"]["scratch"]) == timer
    # Check console script declaration in pyproject.toml.
    import tomllib

    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    scripts = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["scripts"]
    assert scripts["moxi-launcher-scratch"] == "moxi_launcher.scratch:main"
    # Queue off by default; timer sweeps anyway when scratch.enabled is on.
    assert config.load("launcher", settings.schema())["queue.enabled"] is False
    conn = _init_store()
    try:
        job = _add_job(conn, "j-timer", state="done", ended_s=NOW - 2 * 3600)
    finally:
        conn.close()
    place = _make_job_dir(job, made_s=NOW - 3 * 3600)
    swept = scratch.sweep(now=NOW, respect_enabled=True)
    assert [e.name for e in swept.removed] == [place.name]
    assert not place.exists()


def test_timer_does_nothing_when_scratch_enabled_is_off_but_hand_remove_sweeps(capsys):
    config.set_value("launcher", "scratch.enabled", value=False, by="test")
    conn = _init_store()
    try:
        job = _add_job(conn, "j-off", state="done", ended_s=NOW - 2 * 3600)
    finally:
        conn.close()
    place = _make_job_dir(job, made_s=NOW - 3 * 3600)

    # Timer run respects scratch.enabled = false and removes nothing.
    skipped = scratch.sweep(now=NOW, respect_enabled=True)
    assert skipped.skipped_disabled and place.is_dir()
    assert scratch.main([]) == codes.OK
    assert "scratch.enabled is off" in capsys.readouterr().out
    assert place.is_dir()

    # Explicit hand sweep still removes it.
    done = scratch.sweep(now=NOW, respect_enabled=False)
    assert [e.name for e in done.removed] == [place.name]
    assert not place.exists()


# -- D0: store missing or unreadable, never created --------------------------------------


def test_d0_missing_store_keeps_dirs_and_creates_nothing():
    place = _make_launch_dir("req-missing-store")
    db_path = store.path()
    assert not db_path.exists()

    swept = scratch.sweep(now=NOW, include_owner_gone=True)
    assert swept.store_error is not None
    assert not swept.removed
    assert [e.kept.check for e in swept.kept if e.kept is not None] == [scratch.D0]
    assert place.is_dir()
    assert not db_path.exists()
    assert not db_path.with_name(db_path.name + "-wal").exists()
    assert not db_path.with_name(db_path.name + "-shm").exists()


def test_d0_empty_corrupt_too_new_and_missing_queue_table_keep_everything():
    place = _make_launch_dir("req-bad-store")
    db_path = store.path()
    db_path.parent.mkdir(parents=True, exist_ok=True)

    # Empty SQLite file (schema version 0).
    sqlite3.connect(db_path).close()
    res = scratch.sweep(now=NOW, include_owner_gone=True)
    assert res.kept and res.kept[0].kept.check == scratch.D0 and place.is_dir()

    # Corrupt file.
    db_path.write_bytes(b"not a sqlite database")
    res = scratch.sweep(now=NOW, include_owner_gone=True)
    assert res.kept and res.kept[0].kept.check == scratch.D0 and place.is_dir()

    # Pre-queue schema (launches + events, missing queue_jobs): read-only must not migrate.
    db_path.unlink()
    raw_conn = sqlite3.connect(db_path)
    raw_conn.executescript(
        "CREATE TABLE launches (request_id TEXT PRIMARY KEY); "
        "CREATE TABLE events (id INTEGER PRIMARY KEY); "
        "PRAGMA user_version = 1;"
    )
    raw_conn.close()
    res = scratch.sweep(now=NOW, include_owner_gone=True)
    assert res.kept and res.kept[0].kept.check == scratch.D0 and place.is_dir()
    check_conn = sqlite3.connect(db_path)
    assert check_conn.execute("PRAGMA user_version").fetchone()[0] == 1
    check_conn.close()

    # Schema version newer than this launcher knows.
    raw_conn = sqlite3.connect(db_path)
    raw_conn.execute(f"PRAGMA user_version = {len(store.STEPS) + 5}")
    raw_conn.close()
    res = scratch.sweep(now=NOW, include_owner_gone=True)
    assert res.kept and res.kept[0].kept.check == scratch.D0 and place.is_dir()


# -- D1: place checks --------------------------------------------------------------------


def test_d1_keeps_symlink_file_reparse_other_device_and_nested_mount(tmp_path, monkeypatch):
    conn = _init_store()
    try:
        job = _add_job(conn, "j-d1", state="done", ended_s=NOW - 2 * 3600)
    finally:
        conn.close()
    root_dir = scratch.scratch_root()
    root_dir.mkdir(parents=True, exist_ok=True)

    # Regular file under scratch root.
    plain_file = root_dir / "stray.txt"
    plain_file.write_text("hi", encoding="utf-8")

    # Symlink under scratch root.
    outside = tmp_path / "outside"
    outside.mkdir()
    link_entry = root_dir / "link-entry"
    _link_or_skip(link_entry, outside, is_dir=True)

    # Valid directory tested against mocked reparse point, other device, and nested mount.
    real_dir = _make_job_dir(job, made_s=NOW - 3 * 3600)

    listed = scratch.inspect(now=NOW)
    by_name = {e.name: e for e in listed.entries}
    assert by_name["stray.txt"].kept.check == scratch.D1 and by_name["stray.txt"].not_ours
    assert by_name["link-entry"].kept.check == scratch.D1 and by_name["link-entry"].not_ours
    assert by_name[real_dir.name].fate == scratch.REMOVABLE

    # Reparse point at top level.
    monkeypatch.setattr(owned, "is_reparse_point", lambda _st: True)
    kept_rp = scratch.sweep(now=NOW)
    assert {e.name: e.kept.check for e in kept_rp.kept}[real_dir.name] == scratch.D1
    assert real_dir.is_dir()
    monkeypatch.undo()

    # Top-level entry on another device.
    real_lstat = os.lstat

    def other_dev(path, *a, **kw):
        st = real_lstat(path, *a, **kw)
        if Path(path).name == real_dir.name:
            return _on_another_device(st)
        return st

    monkeypatch.setattr(os, "lstat", other_dev)
    kept_dev = scratch.sweep(now=NOW)
    monkeypatch.undo()
    assert {e.name: e.kept.check for e in kept_dev.kept}[real_dir.name] == scratch.D1
    assert real_dir.is_dir()

    # Nested mount listed by system mount table.
    nested = real_dir / "mounted"
    nested.mkdir()
    monkeypatch.setattr(owned, "_mount_table", lambda: [str(nested)])
    listed_mnt = scratch.inspect(now=NOW)
    kept_mnt = scratch.sweep(now=NOW)
    monkeypatch.undo()
    assert {e.name: e.kept.check for e in listed_mnt.kept}[real_dir.name] == scratch.D1
    assert {e.name: e.kept.check for e in kept_mnt.kept}[real_dir.name] == scratch.D1
    assert real_dir.is_dir()

    # Nested entry on another device.
    real_entry_stat = owned.entry_stat

    def nested_other_dev(entry):
        st = real_entry_stat(entry)
        if entry.name == "mounted":
            return _on_another_device(st)
        return st

    monkeypatch.setattr(owned, "entry_stat", nested_other_dev)
    kept_nested_dev = scratch.sweep(now=NOW)
    monkeypatch.undo()
    assert {e.name: e.kept.check for e in kept_nested_dev.kept}[real_dir.name] == scratch.D1
    assert real_dir.is_dir()


# -- D2: marker checks -------------------------------------------------------------------


def test_d2_keeps_missing_unparsable_foreign_wrong_name_other_host_and_symlink_marker(
        tmp_path):
    conn = _init_store()
    try:
        _add_launch(conn, "r-d2", state="failed", created_s=NOW - 5 * 86400)
    finally:
        conn.close()
    root_dir = scratch.scratch_root()
    root_dir.mkdir(parents=True, exist_ok=True)

    # Missing marker.
    no_marker = root_dir / "no-marker"
    no_marker.mkdir()

    # Unparsable JSON.
    bad_json = root_dir / "launch-bad"
    bad_json.mkdir()
    (bad_json / scratch.MARKER_NAME).write_text("{broken", encoding="utf-8")

    # Foreign marker (unknown kind).
    foreign = root_dir / "foreign"
    foreign.mkdir()
    (foreign / scratch.MARKER_NAME).write_text(
        json.dumps({"kind": "other", "name": "foreign", "host": scratch.host(),
                    "made_at": _stamp(NOW - 5 * 86400)}), encoding="utf-8")

    # Wrong folder name in marker.
    wrong_name = root_dir / "launch-r-d2"
    wrong_name.mkdir()
    (wrong_name / scratch.MARKER_NAME).write_text(
        json.dumps({"kind": "launch", "request_id": "r-d2", "name": "launch-other",
                    "host": scratch.host(), "made_at": _stamp(NOW - 5 * 86400)}),
        encoding="utf-8")

    # Other host.
    other_host = _make_launch_dir("r-other-host", marker_host="remote-box.invalid")

    # Symlink marker file.
    link_dir = root_dir / "launch-sym"
    link_dir.mkdir()
    real_marker = tmp_path / "real-marker.json"
    real_marker.write_text(
        json.dumps({"kind": "launch", "request_id": "sym", "name": "launch-sym",
                    "host": scratch.host(), "made_at": _stamp(NOW - 5 * 86400)}),
        encoding="utf-8")
    _link_or_skip(link_dir / scratch.MARKER_NAME, real_marker, is_dir=False)

    swept = scratch.sweep(now=NOW, include_owner_gone=True)
    assert not swept.removed
    by_name = {e.name: e for e in swept.kept}
    for name in (no_marker.name, bad_json.name, foreign.name, wrong_name.name,
                 other_host.name, link_dir.name):
        assert by_name[name].kept.check == scratch.D2
        assert by_name[name].not_ours
        assert by_name[name].owner_state == scratch.STATE_NOT_OURS
        assert (root_dir / name).is_dir()


# -- D3: owner ended (queue jobs and launches) -------------------------------------------


def test_d3_queue_job_states_and_owner_gone():
    conn = _init_store()
    try:
        j_run = _add_job(conn, "j-running", state="running")
        j_hand = _add_job(conn, "j-hand", state="running",
                          runs=[{"run": 1, "ended_by_hand": True}])
        j_wait = _add_job(conn, "j-waiting", state="waiting")
        j_done = _add_job(conn, "j-done", state="done", ended_s=NOW - 2 * 3600)
        j_other = _add_job(conn, "j-other", state="done", ended_s=NOW - 5 * 86400)
    finally:
        conn.close()

    d_run = _make_job_dir(j_run, made_s=NOW - 5 * 86400)
    d_hand = _make_job_dir(j_hand, made_s=NOW - 5 * 86400)
    d_wait = _make_job_dir(j_wait, made_s=NOW - 5 * 86400)
    d_done = _make_job_dir(j_done, made_s=NOW - 5 * 86400)

    # Owner gone: seq does not exist in queue_jobs.
    ghost_created = _stamp(NOW - 10 * 86400)
    ghost_name = scratch.job_dir_name(999, ghost_created)
    d_ghost = scratch.scratch_root() / ghost_name
    d_ghost.mkdir(parents=True, exist_ok=True)
    (d_ghost / scratch.MARKER_NAME).write_text(json.dumps({
        "kind": "job", "seq": 999, "job_id": "j-ghost", "created_at": ghost_created,
        "name": ghost_name, "host": scratch.host(), "made_at": _stamp(NOW - 5 * 86400),
    }), encoding="utf-8")

    # Owner gone: seq exists (j_other), but job_id/created_at do not match (recreated DB).
    stale_created = _stamp(NOW - 20 * 86400)
    stale_name = scratch.job_dir_name(j_other.seq, stale_created)
    d_stale = scratch.scratch_root() / stale_name
    d_stale.mkdir(parents=True, exist_ok=True)
    (d_stale / scratch.MARKER_NAME).write_text(json.dumps({
        "kind": "job", "seq": j_other.seq, "job_id": "j-old-store",
        "created_at": stale_created, "name": stale_name, "host": scratch.host(),
        "made_at": _stamp(NOW - 5 * 86400),
    }), encoding="utf-8")

    swept = scratch.sweep(now=NOW)
    assert [e.name for e in swept.removed] == [d_done.name]
    assert not d_done.exists()
    kept = {e.name: e for e in swept.kept}
    for name in (d_run.name, d_hand.name, d_wait.name):
        assert kept[name].kept.check == scratch.D3
        assert kept[name].owner_state == scratch.STATE_RUNNING
        assert not kept[name].owner_gone
    for name in (d_ghost.name, d_stale.name):
        assert kept[name].kept.check == scratch.D3
        assert kept[name].owner_state == scratch.STATE_OWNER_GONE
        assert kept[name].owner_gone


def test_d3_launches_live_waiter_reused_pid_spawning_and_ended_paths():
    live_proc, live_pid, live_started = _start_subproc([sys.executable, "-c", _WAITER_CODE])
    waiter_proc, w_pid, w_started = _start_subproc([sys.executable, "-c", _WAITER_CODE])
    dead_pid, dead_started = _dead_pid()
    try:
        conn = _init_store()
        try:
            # Kept by D3: live slot launch, live terminal launch (endpoint), live waiter,
            # reused pid (no pid_started) and spawning within grace.
            _add_launch(conn, "r-slot-live", target="slot", pid=live_pid,
                        pid_started=live_started)
            _add_launch(conn, "r-term-ep-live", target="terminal",
                        endpoint=f"{live_pid}@{live_started}")
            _add_launch(conn, "r-waiter-live", target="headless", pid=dead_pid,
                        pid_started=dead_started,
                        values={"waiter": {"pid": w_pid, "started": w_started}})
            _add_launch(conn, "r-reused-pid", target="terminal", pid=os.getpid(),
                        pid_started=None)
            _add_launch(conn, "r-spawning-fresh", state="spawning",
                        created_s=NOW - 30, updated_s=NOW - 30)
            _add_launch(conn, "r-no-proc", state="started")

            # Removable (past 3d keep and 1h quiet): ended event, failed row, dead slot
            # launch, dead terminal launch (pid & gone endpoint), spawning past grace.
            _add_launch(conn, "r-ended", target="headless", pid=dead_pid,
                        pid_started=dead_started, ended_event_s=NOW - 4 * 86400)
            _add_launch(conn, "r-failed", state="failed", created_s=NOW - 4 * 86400)
            _add_launch(conn, "r-slot-dead", target="slot", pid=dead_pid,
                        pid_started=dead_started, created_s=NOW - 4 * 86400)
            _add_launch(conn, "r-term-dead", target="terminal",
                        endpoint=f"{dead_pid}@{dead_started}", created_s=NOW - 4 * 86400)
            _add_launch(conn, "r-spawning-old", state="spawning",
                        created_s=NOW - 4 * 86400, updated_s=NOW - 4 * 86400)
        finally:
            conn.close()

        kept_ids = ["r-slot-live", "r-term-ep-live", "r-waiter-live", "r-reused-pid",
                    "r-spawning-fresh"]
        gone_ids = ["r-ended", "r-failed", "r-slot-dead", "r-term-dead", "r-spawning-old"]
        gone_ids.append("r-no-proc")
        for rid in kept_ids + gone_ids + ["r-owner-gone"]:
            _make_launch_dir(rid, made_s=NOW - 5 * 86400)

        swept = scratch.sweep(now=NOW)
        assert {e.name for e in swept.removed} == {
            scratch.launch_dir_name(rid) for rid in gone_ids}
        kept_map = {e.name: e for e in swept.kept}
        for rid in kept_ids:
            entry = kept_map[scratch.launch_dir_name(rid)]
            assert entry.kept.check == scratch.D3
            assert not entry.owner_gone
        owner_gone = kept_map[scratch.launch_dir_name("r-owner-gone")]
        assert owner_gone.kept.check == scratch.D3 and owner_gone.owner_gone
    finally:
        _stop_subproc(live_proc)
        _stop_subproc(waiter_proc)


# -- D4 (keep) and D5 (quiet) ------------------------------------------------------------


def test_d4_keep_windows_for_done_job_failed_job_and_launch():
    conn = _init_store()
    try:
        # Done job ended 2h ago: default done_keep_days=0 -> passes D4 and D5 -> removed.
        j_done = _add_job(conn, "j-done", state="done", ended_s=NOW - 2 * 3600)
        # Failed job ended 2d ago: default keep_days=3 -> kept by D4.
        j_fail = _add_job(conn, "j-fail", state="failed", ended_s=NOW - 2 * 86400)
        # Removed job ended 4d ago: default keep_days=3 -> removed.
        j_rem = _add_job(conn, "j-rem", state="removed", ended_s=NOW - 4 * 86400)
        # Launch ended 2d ago: default keep_days=3 -> kept by D4.
        _add_launch(conn, "r-recent", state="failed", created_s=NOW - 2 * 86400)
    finally:
        conn.close()

    d_done = _make_job_dir(j_done, made_s=NOW - 3 * 3600)
    d_fail = _make_job_dir(j_fail, made_s=NOW - 3 * 86400)
    d_rem = _make_job_dir(j_rem, made_s=NOW - 5 * 86400)
    d_launch = _make_launch_dir("r-recent", made_s=NOW - 3 * 86400)

    swept = scratch.sweep(now=NOW)
    assert {e.name for e in swept.removed} == {d_done.name, d_rem.name}
    kept = {e.name: e for e in swept.kept}
    assert kept[d_fail.name].kept.check == scratch.D4
    assert kept[d_launch.name].kept.check == scratch.D4


def test_d5_keeps_recent_marker_and_recent_file_change():
    conn = _init_store()
    try:
        j_marker = _add_job(conn, "j-recent-marker", state="done", ended_s=NOW - 2 * 3600)
        j_file = _add_job(conn, "j-recent-file", state="done", ended_s=NOW - 2 * 3600)
    finally:
        conn.close()

    # Marker written 30 minutes ago (< 1h quiet_hours).
    d_marker = _make_job_dir(j_marker, made_s=NOW - 1800)
    # Marker written 3h ago, but file inside changed 10 minutes before real current time.
    real_now = time.time()
    d_file = _make_job_dir(j_file, made_s=real_now - 3 * 3600)
    (d_file / "fresh.txt").write_text("active", encoding="utf-8")

    # Use real_now for d_file check (fresh.txt has real ctime ~ real_now).
    swept_marker = scratch.sweep(now=NOW)
    assert {e.name: e.kept.check for e in swept_marker.kept}[d_marker.name] == scratch.D5
    assert d_marker.is_dir()

    # Re-create j_file ended 2h before real_now so D4 passes at real_now.
    conn = _init_store()
    try:
        j_file2 = _add_job(conn, "j-recent-file-2", state="done",
                           created_s=real_now - 4 * 3600, ended_s=real_now - 2 * 3600)
    finally:
        conn.close()
    d_file2 = _make_job_dir(j_file2, made_s=real_now - 3 * 3600)
    (d_file2 / "fresh.txt").write_text("active", encoding="utf-8")

    swept_file = scratch.sweep(now=real_now)
    assert {e.name: e.kept.check for e in swept_file.kept}[d_file2.name] == scratch.D5
    assert d_file2.is_dir()


# -- D6: process in use across all five fields -------------------------------------------


@pytest.mark.parametrize("field", ["cwd", "open_file", "mapped_file", "argv", "env"])
def test_d6_keeps_dir_used_by_process_for_each_field(field):
    conn = _init_store()
    try:
        job = _add_job(conn, f"j-d6-{field}", state="done", ended_s=NOW - 2 * 3600)
    finally:
        conn.close()
    place = _make_job_dir(job, made_s=NOW - 3 * 3600)
    data_file = place / "data.bin"
    data_file.write_bytes(b"hello scratch world" * 100)

    how: dict = {}
    stdin_line: str | None = None
    if field == "cwd":
        argv = [sys.executable, "-c", _WAITER_CODE]
        how = {"cwd": place}
    elif field == "open_file":
        argv = [sys.executable, "-c", _HOLDER_CODE]
        stdin_line = str(place / "held.txt")
    elif field == "mapped_file":
        argv = [sys.executable, "-c", _MAPPER_CODE]
        stdin_line = str(data_file)
    elif field == "argv":
        argv = [sys.executable, "-c", _WAITER_CODE, f"--basetemp={place / 'bt'}"]
    else:
        argv = [sys.executable, "-c", _WAITER_CODE]
        how = {"env": {**os.environ, "MOXI_LAUNCHER_SCRATCH": str(place)}}

    process, pid, _ = _start_subproc(argv, stdin_line=stdin_line, **how)
    try:
        swept = scratch.sweep(now=NOW)
        assert not swept.removed
        assert len(swept.kept) == 1
        entry = swept.kept[0]
        assert entry.kept.check == scratch.D6
        assert any(f"pid {pid} (" in user for user in entry.kept.users)
        assert place.is_dir()
    finally:
        _stop_subproc(process)

    # Once the process exits, the next sweep removes it.
    after = scratch.sweep(now=NOW)
    assert [e.name for e in after.removed] == [place.name]
    assert not place.exists()


# -- re-read before removal --------------------------------------------------------------


def test_reread_before_removal_keeps_dir_changed_between_judge_and_remove(monkeypatch):
    conn = _init_store()
    try:
        job = _add_job(conn, "j-reread", state="done", ended_s=NOW - 2 * 3600)
    finally:
        conn.close()
    place = _make_job_dir(job, made_s=NOW - 3 * 3600)

    judged_once = False
    real_using = owned.Processes.using
    real_changed = owned.changed_since

    def mark_judged(self, at):
        nonlocal judged_once
        result = real_using(self, at)
        judged_once = True
        return result

    def changed_on_reread(at: Path, since_s: float) -> str | None:
        if judged_once:
            return str(at / "late.txt")
        return real_changed(at, since_s)

    monkeypatch.setattr(owned.Processes, "using", mark_judged)
    monkeypatch.setattr(owned, "changed_since", changed_on_reread)
    swept = scratch.sweep(now=NOW)
    monkeypatch.undo()

    assert not swept.removed
    assert swept.kept[0].kept.check == scratch.D5
    assert "late.txt" in swept.kept[0].kept.why
    assert place.is_dir()


def test_reread_before_removal_keeps_dir_claimed_by_process_between_judge_and_remove(
        monkeypatch):
    conn = _init_store()
    try:
        job = _add_job(conn, "j-reread-proc", state="done", ended_s=NOW - 2 * 3600)
    finally:
        conn.close()
    place = _make_job_dir(job, made_s=NOW - 3 * 3600)

    calls = 0

    def using_on_reread(self, at):
        nonlocal calls
        calls += 1
        return [] if calls == 1 else [f"pid 99999 (late): {place}"]

    monkeypatch.setattr(owned.Processes, "using", using_on_reread)
    swept = scratch.sweep(now=NOW)
    monkeypatch.undo()

    assert not swept.removed
    assert swept.kept[0].kept.check == scratch.D6
    assert "pid 99999" in swept.kept[0].kept.users[0]
    assert place.is_dir()


@pytest.mark.parametrize(("changed", "check"), [
    ("d0", scratch.D0),
    ("d3", scratch.D3),
    ("d4", scratch.D4),
    ("d1", scratch.D1),
    ("d2", scratch.D2),
])
def test_reread_before_removal_rechecks_store_owner_keep_place_and_marker(
        monkeypatch, changed, check):
    conn = _init_store()
    try:
        job = _add_job(conn, f"j-reread-{changed}", state="done", ended_s=NOW - 2 * 3600)
    finally:
        conn.close()
    place = _make_job_dir(job, made_s=NOW - 3 * 3600)

    if changed == "d0":
        real_open = scratch._open_stores
        opens = 0

        @contextmanager
        def open_stores(env=None):
            nonlocal opens
            opens += 1
            if opens == 2:
                yield None, "the store became unreadable"
            else:
                with real_open(env) as opened:
                    yield opened

        monkeypatch.setattr(scratch, "_open_stores", open_stores)
    elif changed in ("d3", "d4"):
        real_owner = scratch._check_owner
        owner_reads = 0

        def check_owner(raw_conn, checked_place, marker, *, now):
            nonlocal owner_reads
            owner_reads += 1
            found = real_owner(raw_conn, checked_place, marker, now=now)
            if owner_reads != 2:
                return found
            if changed == "d3":
                return scratch._OwnerCheck(
                    state=scratch.STATE_RUNNING,
                    kept=scratch.Kept(place, scratch.D3, "the owner started again"))
            return scratch._OwnerCheck(
                    state=scratch.STATE_ENDED, ended_at=_stamp(NOW + 3600),
                    ended_at_s=NOW + 3600,
                is_done_job=True)

        monkeypatch.setattr(scratch, "_check_owner", check_owner)
    elif changed == "d1":
        real_place = scratch._check_place
        place_reads = 0

        def check_place(checked_place, real_root, root_dev, **mounts):
            nonlocal place_reads
            place_reads += 1
            if place_reads == 2:
                return scratch.Kept(place, scratch.D1, "the place changed")
            return real_place(checked_place, real_root, root_dev, **mounts)

        monkeypatch.setattr(scratch, "_check_place", check_place)
    else:
        real_marker = scratch.read_marker
        marker_reads = 0

        def read_marker(checked_place, *, expected_host=None):
            nonlocal marker_reads
            marker_reads += 1
            if marker_reads == 2:
                return scratch.Kept(place, scratch.D2, "the marker changed")
            return real_marker(checked_place, expected_host=expected_host)

        monkeypatch.setattr(scratch, "read_marker", read_marker)

    swept = scratch.sweep(now=NOW)

    assert not swept.removed and place.is_dir()
    assert swept.kept[0].kept.check == check


# -- trash log, failed rename, taken name, partial delete retry --------------------------


def test_trash_failed_rename_taken_name_and_retry_from_log(monkeypatch):
    conn = _init_store()
    try:
        j1 = _add_job(conn, "j-rename-fail", state="done", ended_s=NOW - 2 * 3600)
        j2 = _add_job(conn, "j-taken", state="done", ended_s=NOW - 2 * 3600)
    finally:
        conn.close()
    d1 = _make_job_dir(j1, made_s=NOW - 3 * 3600)
    d2 = _make_job_dir(j2, made_s=NOW - 3 * 3600)

    # Pre-existing trash entry with same name as d2 keeps d2.
    tdir = scratch.trash_dir()
    (tdir / d2.name).mkdir(parents=True)

    # Simulate failed rename on d1.
    real_rename = os.rename

    def fail_d1(src, dst):
        if Path(src).name == d1.name:
            raise OSError(18, "Invalid cross-device link")
        return real_rename(src, dst)

    monkeypatch.setattr(owned.os, "rename", fail_d1)
    swept = scratch.sweep(now=NOW)
    monkeypatch.undo()

    assert not swept.removed
    kept = {e.name: e for e in swept.kept}
    assert kept[d1.name].kept.check == scratch.REMOVAL
    assert kept[d2.name].kept.check == scratch.REMOVAL
    assert d1.is_dir() and d2.is_dir()
    # Foreign trash entry (not in log) is listed and left.
    assert any(t.name == d2.name and t.fate == owned.LEFT for t in swept.trash)

    # Partial delete / interrupted run: trash entry logged RENAMED with no DELETED line.
    partial_name = "job-77-20350610120000000000"
    partial_dir = tdir / partial_name
    (partial_dir / "nested").mkdir(parents=True)
    (partial_dir / "nested" / "leftover.txt").write_text("x", encoding="utf-8")
    tlog = scratch.trash_log()
    tlog.write(owned.RENAMED, scratch.scratch_root() / partial_name,
               {"kind": "job", "seq": 77, "job_id": "j-77", "entry": partial_name})

    listed = scratch.inspect(now=NOW)
    assert any(t.name == partial_name and t.fate == owned.WOULD_DELETE
               for t in listed.trash)

    retried = scratch.sweep(now=NOW)
    assert any(t.name == partial_name and t.fate == owned.DELETED for t in retried.trash)
    assert not partial_dir.exists()
    records = files.read_records(scratch.log_file())
    assert any(r.get("act") == owned.DELETED and r.get("entry") == partial_name
               and r.get("gone") is True for r in records)


def test_partial_delete_is_unfinished_retried_and_reported_by_doctor(monkeypatch):
    conn = _init_store()
    try:
        job = _add_job(conn, "j-partial", state="done", ended_s=NOW - 2 * 3600)
    finally:
        conn.close()
    place = _make_job_dir(job, made_s=NOW - 3 * 3600)
    (place / "read-only.txt").write_text("x", encoding="utf-8")

    monkeypatch.setattr(owned, "delete", lambda _path: None)
    partial = scratch.sweep(now=NOW)
    monkeypatch.undo()

    assert not partial.removed and [one.name for one in partial.left] == [place.name]
    assert "unfinished 1" in partial.run_line()
    trash_place = scratch.trash_dir() / place.name
    assert not place.exists() and trash_place.is_dir()
    records = files.read_records(scratch.log_file())
    assert records[-1]["act"] == owned.DELETED and records[-1]["gone"] is False

    listed = scratch.inspect(now=NOW)
    assert [(one.name, one.fate) for one in listed.unfinished_trash] == [
        (place.name, owned.WOULD_DELETE)]
    row = doctor.scratch_row(now=NOW)
    assert row.state == "warn" and place.name in row.detail
    assert row.problem == "A scratch folder is only half removed"
    assert row.fix_words == "Remove what is due and finish what is half removed"
    assert row.fix_command == pasted_line(["moxi", "launcher", "scratch", "remove"])

    retried = scratch.sweep(now=NOW)
    assert [(one.name, one.fate) for one in retried.trash] == [
        (place.name, owned.DELETED)]
    assert not trash_place.exists()


# -- time limit and lock -----------------------------------------------------------------


def test_time_limit_stops_removals_and_reports_remaining_in_run_line(monkeypatch):
    conn = _init_store()
    try:
        j1 = _add_job(conn, "j-t1", state="done", ended_s=NOW - 2 * 3600)
        j2 = _add_job(conn, "j-t2", state="done", ended_s=NOW - 2 * 3600)
        j3 = _add_job(conn, "j-t3", state="done", ended_s=NOW - 2 * 3600)
    finally:
        conn.close()
    d1 = _make_job_dir(j1, made_s=NOW - 3 * 3600)
    d2 = _make_job_dir(j2, made_s=NOW - 3 * 3600)
    d3 = _make_job_dir(j3, made_s=NOW - 3 * 3600)

    # First check returns 0.0 (start), second (for d1) returns 10.0, third+ returns 200.0.
    ticks = iter([0.0, 10.0, 200.0, 200.0, 200.0])
    monkeypatch.setattr(scratch, "_monotonic", lambda: next(ticks, 200.0))

    swept = scratch.sweep(now=NOW)
    assert swept.timed_out is True
    assert len(swept.removed) == 1 and len(swept.left) == 2
    assert not d1.exists() and d2.is_dir() and d3.is_dir()
    assert "2 removable left" in swept.run_line()


def test_lock_held_stops_concurrent_sweep_and_cli(capsys):
    where = scratch.lock_path()
    where.parent.mkdir(parents=True, exist_ok=True)
    locker_code = (
        "import os, sys, time\n"
        "from pathlib import Path\n"
        "from moxi import files\n"
        "with files.lock(Path(sys.argv[1]), timeout_s=0):\n"
        "    print('up', os.getpid(), flush=True)\n"
        "    time.sleep(60)\n"
    )
    process, pid, _ = _start_subproc([sys.executable, "-c", locker_code, str(where)])
    try:
        with pytest.raises(scratch.ScratchBusy) as raised:
            scratch.sweep(now=NOW)
        assert raised.value.exit_code == codes.TEMPFAIL
        assert raised.value.holder == pid
        assert scratch.main([]) == codes.TEMPFAIL
        assert "another scratch sweep is running" in capsys.readouterr().out
        assert cli.main(["scratch", "remove"]) == codes.TEMPFAIL
    finally:
        _stop_subproc(process)


# -- CLI scratch list and scratch remove -------------------------------------------------


def test_a_listing_reads_the_mount_table_once_and_a_sweep_anew_for_each_place(monkeypatch):
    conn = _init_store()
    try:
        jobs = [_add_job(conn, f"j-{number}", state="done", ended_s=NOW - 2 * 3600)
                for number in range(3)]
    finally:
        conn.close()
    for job in jobs:
        _make_job_dir(job, made_s=NOW - 3 * 3600)
    reads: list = []
    monkeypatch.setattr(owned, "_mount_table", lambda: reads.append(1) or [])
    assert len(scratch.inspect(now=NOW).entries) == 3
    assert len(reads) == 1
    reads.clear()
    scratch.sweep(now=NOW)
    assert len(reads) >= 3


def test_cli_scratch_list_and_remove_and_owner_gone(capsys, monkeypatch):
    time_settings("Asia/Kolkata", "24-hour")
    conn = _init_store()
    try:
        j_done = _add_job(conn, "j-cli-done", state="done", ended_s=NOW - 2 * 3600)
        _add_launch(conn, "r-cli-live", target="terminal", pid=os.getpid(),
                    pid_started=None, identity="fleet-helper")
    finally:
        conn.close()

    d_done = _make_job_dir(j_done, made_s=NOW - 3 * 3600)
    d_live = _make_launch_dir("r-cli-live", made_s=NOW - 3 * 3600)
    d_gone = _make_launch_dir("r-cli-gone", made_s=NOW - 3 * 3600)
    d_gone_busy = _make_launch_dir("r-cli-gone-fresh", made_s=NOW - 600)
    d_not_ours = scratch.scratch_root() / "stray-dir"
    d_not_ours.mkdir(parents=True)

    # Unfinished trash entry shown in list.
    unfinished = "launch-old-trash"
    (scratch.trash_dir() / unfinished).mkdir(parents=True)
    scratch.trash_log().write(owned.RENAMED, scratch.scratch_root() / unfinished,
                              {"kind": "launch", "request_id": "old-trash",
                               "entry": unfinished})

    monkeypatch.setattr(scratch, "_now", lambda: NOW)

    # scratch list (text) formats times via moxi.times and names owner/state/trash.
    assert cli.main(["scratch", "list"]) == codes.OK
    out = capsys.readouterr().out
    assert_no_raw_times(out, "24-hour")
    assert f"job j-cli-done (seq {j_done.seq})" in out
    assert "launch r-cli-live (fleet-helper)" in out
    assert "owner gone" in out
    assert "not ours" in out
    assert unfinished in out

    # scratch list --json.
    assert cli.main(["scratch", "list", "--json"]) == codes.OK
    data = json.loads(capsys.readouterr().out)
    entries = {e["name"]: e for e in data["entries"]}
    assert entries[d_done.name]["fate"] == scratch.REMOVABLE
    assert entries[d_live.name]["owner"]["agent"] == "fleet-helper"
    assert entries[d_gone.name]["owner_gone"] is True
    assert entries[d_not_ours.name]["not_ours"] is True
    assert any(t["name"] == unfinished and t["fate"] == owned.WOULD_DELETE
               for t in data["trash"])

    # scratch remove without --owner-gone removes d_done and unfinished trash, keeps d_gone.
    assert cli.main(["scratch", "remove", "--json"]) == codes.OK
    rem = json.loads(capsys.readouterr().out)
    assert rem["summary"]["removed"] == 1
    assert not d_done.exists() and not (scratch.trash_dir() / unfinished).exists()
    assert d_gone.is_dir() and d_live.is_dir() and d_not_ours.is_dir()

    # scratch remove --owner-gone removes quiet d_gone, keeps fresh d_gone_busy (D5),
    # live d_live (D3), and stray d_not_ours (D2).
    assert cli.main(["scratch", "remove", "--owner-gone", "--json"]) == codes.OK
    rem2 = json.loads(capsys.readouterr().out)
    assert rem2["summary"]["removed"] == 1
    assert not d_gone.exists()
    assert d_gone_busy.is_dir() and d_live.is_dir() and d_not_ours.is_dir()

    # --owner-gone help names the checks in plain language.
    with pytest.raises(SystemExit) as helped:
        cli.main(["scratch", "remove", "--help"])
    assert helped.value.code == codes.OK
    help_text = capsys.readouterr().out
    assert "checking the place and marker again" in help_text
    assert all(code not in help_text for code in ("D1", "D2", "D5", "D6"))

    # scratch remove never takes a path.
    with pytest.raises(SystemExit) as bad:
        cli.main(["scratch", "remove", str(d_not_ours)])
    assert bad.value.code == codes.USAGE


# -- doctor row --------------------------------------------------------------------------


def test_doctor_scratch_row_reports_overdue_removable_and_owner_gone():
    # Clean and enabled -> ok.
    clean = doctor.scratch_row(now=NOW)
    assert (clean.module, clean.name, clean.state) == ("launcher", "scratch", "ok")

    # Clean and disabled -> off.
    config.set_value("launcher", "scratch.enabled", value=False, by="test")
    off = doctor.scratch_row(now=NOW)
    assert off.state == "off"
    config.set_value("launcher", "scratch.enabled", value=True, by="test")

    # Removable waiting <= 1 day -> still ok.
    conn = _init_store()
    try:
        j_fresh = _add_job(conn, "j-doc-fresh", state="done", ended_s=NOW - 12 * 3600)
    finally:
        conn.close()
    d_fresh = _make_job_dir(j_fresh, made_s=NOW - 14 * 3600)
    ok_recent = doctor.scratch_row(now=NOW)
    assert ok_recent.state == "ok"

    # Add removable folder waiting > 1 day AND two owner-gone folders -> warn naming all.
    conn = _init_store()
    try:
        j_old = _add_job(conn, "j-doc-old", state="done", ended_s=NOW - 3 * 86400)
    finally:
        conn.close()
    d_old = _make_job_dir(j_old, made_s=NOW - 4 * 86400)
    d_gone1 = _make_launch_dir("r-doc-gone-1", made_s=NOW - 4 * 86400)
    d_gone2 = _make_launch_dir("r-doc-gone-2", made_s=NOW - 4 * 86400)

    warn = doctor.scratch_row(now=NOW)
    assert warn.state == "warn"
    assert d_old.name in warn.detail
    assert d_fresh.name not in warn.detail
    assert d_gone1.name in warn.detail and d_gone2.name in warn.detail
    assert warn.problem == "Scratch folders wait to be removed, for more than one reason"
    assert warn.fix_words == ("Remove what is due and the folders whose owner is gone, and "
                              "finish what is half removed")
    assert warn.fix_command == pasted_line(
        ["moxi", "launcher", "scratch", "remove", "--owner-gone"])


@pytest.mark.parametrize(("overdue", "gone", "unfinished", "problem", "command"), [
    (1, 0, 0, "A scratch folder that could be removed has waited over a day", []),
    (2, 0, 0, "Scratch folders that could be removed have waited over a day", []),
    (0, 1, 0, "A scratch folder is left whose owner is gone", ["--owner-gone"]),
    (0, 2, 0, "Scratch folders are left whose owner is gone", ["--owner-gone"]),
    (0, 0, 2, "Scratch folders are only half removed", []),
    (1, 0, 1, "Scratch folders wait to be removed, for more than one reason", []),
])
def test_the_doctor_scratch_row_says_each_fault_alone(monkeypatch, overdue, gone,
                                                      unfinished, problem, command):
    from types import SimpleNamespace

    def entries(count):
        return tuple(SimpleNamespace(name=f"folder-{n}") for n in range(count))

    monkeypatch.setattr(scratch, "inspect", lambda **kwargs: SimpleNamespace(
        store_error=None, entries=(), overdue=entries(overdue),
        owner_gone_entries=entries(gone), unfinished_trash=entries(unfinished),
        enabled=True))
    row = doctor.scratch_row(now=NOW)
    assert row.state == "warn" and row.problem == problem
    assert row.fix_words == (
        "Remove what is due and the folders whose owner is gone, and finish what is half "
        "removed" if gone else "Remove what is due and finish what is half removed")
    assert row.fix_command == pasted_line(["moxi", "launcher", "scratch", "remove", *command])


def test_unreadable_root_is_shown_by_list_remove_and_doctor(monkeypatch):
    problem = "scratch root can't be listed: access denied"
    monkeypatch.setattr(scratch, "_list_root", lambda root: (root, 1, [], problem))

    listed = scratch.inspect(now=NOW)
    removed = scratch.sweep(now=NOW)
    row = doctor.scratch_row(now=NOW)

    assert listed.lines() == [f"scratch folders could not be checked: {problem}"]
    assert removed.run_line() == f"scratch sweep could not check folders: {problem}"
    assert row.state == "warn" and problem in row.detail
    assert row.problem == ("Scratch folders could not be checked, so what waits to be "
                           "removed isn't known")
    assert row.fix is None and row.fix_words is None and row.fix_command is None


def test_runtime_store_error_is_reported_by_timer_verb_and_doctor(capsys, monkeypatch):
    def broken(*args, **kwargs):
        raise sqlite3.OperationalError("database became unreadable")

    monkeypatch.setattr(scratch, "_run_sweep", broken)

    assert scratch.main([]) == codes.ERROR
    assert "scratch sweep could not run" in capsys.readouterr().err
    assert cli.main(["scratch", "list"]) == codes.ERROR
    assert "scratch sweep could not run" in capsys.readouterr().err
    row = doctor.scratch_row(now=NOW)
    assert row.state == "warn" and "database became unreadable" in row.detail
    assert row.problem == ("The scratch folders could not be looked at, so what waits to "
                           "be removed isn't known")
    assert row.fix_words == ("Check the launcher's cache and state files, then run the "
                             "launcher checks again")
    assert row.fix_command is None
