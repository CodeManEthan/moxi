"""The quiet gate (`quiet.py`) and `moxi rounds quiet`: tickets, liveness by pid and start
time, write-then-read ordering on both sides, patience, give-up (exit 75) and lock
serialisation."""

from __future__ import annotations

import calendar
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from moxi import source, times

from moxi_rounds import quiet
from moxi_rounds.cli import main

PY = sys.executable


def _wait_for(predicate, *, timeout_s: float = 15.0, step_s: float = 0.02) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(step_s)
    return bool(predicate())


def _fake_clock(monkeypatch, start: float = 1000.0):
    """Patch `quiet._monotonic` and `quiet._sleep` to a deterministic virtual clock."""
    now = [start]
    sleeps: list[float] = []

    def monotonic() -> float:
        return now[0]

    def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        now[0] += seconds

    monkeypatch.setattr(quiet, "_monotonic", monotonic)
    monkeypatch.setattr(quiet, "_sleep", sleep)
    return now, sleeps


def _write_source_record(prefix: Path, *, state: str = source.DONE,
                         at: str = "2026-12-12T10:00:00Z",
                         commit: str = "a" * 40,
                         since: str | None = None) -> Path:
    record: dict[str, object] = {
        "format": source.FORMAT,
        "state": state,
        "at": at,
        "host": "test-host",
        "update": "update this environment from /home/you/src/moxi",
        "sources": [{
            "root": "/home/you/src/moxi",
            "repo": "/home/you/src/moxi",
            "branch": "main",
            "commit": commit,
            "dirty": False,
            "paths": ["packages/rounds"],
        }],
    }
    if state != source.DONE:
        record["since"] = since or "2026-12-12T10:05:00Z"
    path = source.record_path(prefix)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record), encoding="utf-8")
    return path


def _epoch(stamp: str) -> float:
    return float(calendar.timegm(time.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")))


def _clock_at(monkeypatch, stamp: str, *, plus_s: float = 0.0) -> list[float]:
    """Set the wall clock the gate reads a record's `since` against to `stamp` plus
    `plus_s` seconds; the list holds it, so a test can move it on."""
    now = [_epoch(stamp) + plus_s]
    monkeypatch.setattr(quiet, "_now", lambda: now[0])
    return now


def _child_env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


# -- paths, tickets, pending and liveness ------------------------------------------------

def test_gate_paths_sit_under_rounds_state_dir(tmp_path):
    env = {"MOXI_ROUNDS_HOME": str(tmp_path)}
    base = tmp_path / "state" / "rounds" / "quiet"
    assert quiet.quiet_dir(env) == base
    assert quiet.holders_dir(env) == base / "holders"
    assert quiet.pending_file(env) == base / "pending.json"
    assert quiet.lock_file(env) == base / "quiet.lock"


def test_ticket_write_read_and_remove_round_trip():
    ticket = quiet.write_ticket("check", round_name="proj-a/demo", stage="B1")
    assert ticket.path.parent == quiet.holders_dir()
    assert ticket.path.name.startswith(f"{os.getpid()}-")
    assert ticket.path.suffix == ".json"
    assert ticket.alive

    loaded = quiet.read_ticket(ticket.path)
    assert loaded == ticket
    assert loaded.describe() == f"check proj-a/demo B1 (pid {os.getpid()})"
    assert quiet.live_tickets() == [ticket]

    assert quiet.remove(ticket.path) is True
    assert quiet.remove(ticket.path) is True  # already gone
    assert quiet.read_ticket(ticket.path) is None
    assert quiet.live_tickets() == []


def test_reused_pid_with_different_start_time_is_not_live():
    who = quiet.own_process()
    stale_path = quiet.holders_dir() / f"{who.pid}-1.json"
    stale_path.parent.mkdir(parents=True, exist_ok=True)
    stale_path.write_text(json.dumps({
        "pid": who.pid,
        "started": who.started - 120.0,
        "verb": "finish",
        "round_name": "proj-a/demo",
        "stage": "B1",
        "since": "2026-12-12T10:00:00Z",
    }), encoding="utf-8")

    loaded = quiet.read_ticket(stale_path)
    assert loaded is not None
    assert not loaded.alive
    assert quiet.live_tickets() == []
    assert not stale_path.exists()

    pending_path = quiet.pending_file()
    pending_path.write_text(json.dumps({
        "pid": who.pid,
        "started": who.started - 120.0,
        "since": "2026-12-12T10:00:00Z",
        "command": ["true"],
    }), encoding="utf-8")
    assert quiet.read_pending() is not None
    assert quiet.live_pending() is None


def test_real_child_process_ticket_lives_while_running_and_prunes_after_exit(tmp_path):
    """The ticket names the process that wrote it. On Windows a venv's python.exe starts
    the real interpreter as a child of its own, so that is the child's own pid, not the
    Popen's; elsewhere the two are one."""
    ready = tmp_path / "ready"
    script = (
        "import json, os, sys\n"
        "from pathlib import Path\n"
        "from moxi_rounds import quiet\n"
        "ticket = quiet.write_ticket('check', round_name='proj-a/live', stage='B1')\n"
        "said = json.dumps({'path': str(ticket.path), 'pid': os.getpid()})\n"
        f"Path({str(ready) + '.tmp'!r}).write_text(said, encoding='utf-8')\n"
        f"os.replace({str(ready) + '.tmp'!r}, {str(ready)!r})\n"
        "sys.stdin.read(1)\n"
    )
    child = subprocess.Popen([PY, "-c", script], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             env=_child_env())
    try:
        assert _wait_for(ready.is_file), "child did not write its ticket"
        said = json.loads(ready.read_text(encoding="utf-8"))
        ticket_file = Path(said["path"])
        live = quiet.live_tickets()
        assert len(live) == 1
        assert live[0].pid == said["pid"]
        if sys.platform != "win32":
            assert said["pid"] == child.pid
        assert live[0].path == ticket_file
        assert live[0].alive
    finally:
        assert child.stdin is not None
        child.stdin.close()
        child.wait(timeout=15)

    assert quiet.live_tickets() == []
    assert not ticket_file.exists()


def test_malformed_and_dot_files_in_holders_are_ignored():
    target_dir = quiet.holders_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    (target_dir / ".temp.json.12345678.tmp").write_text("partial", encoding="utf-8")
    (target_dir / "bad.json").write_text("{not json", encoding="utf-8")
    (target_dir / "bool-pid.json").write_text(
        json.dumps({"pid": True, "started": 1.0, "verb": "check"}), encoding="utf-8")
    (target_dir / "notes.txt").write_text("ignored", encoding="utf-8")
    assert quiet.live_tickets() == []


# -- gated side: announce, record comparison and wait_clear ------------------------------

def test_announce_succeeds_when_no_pending_and_record_unchanged(tmp_path):
    _write_source_record(tmp_path)
    start_stamp = quiet.record_stamp(prefix=tmp_path)
    assert start_stamp is not None

    ticket = quiet.announce("finish", start_stamp, round_name="proj-a/r", stage="B2",
                            prefix=tmp_path)
    assert ticket is not None
    assert ticket.path.is_file()
    quiet.remove(ticket.path)


def test_announce_backs_off_and_removes_ticket_when_live_pending_stands(tmp_path):
    _write_source_record(tmp_path)
    start_stamp = quiet.record_stamp(prefix=tmp_path)
    pending = quiet.write_pending(["echo", "updating"])
    try:
        assert quiet.announce("finish", start_stamp, round_name="proj-a/r", stage="B2",
                              prefix=tmp_path) is None
        assert quiet.live_tickets() == []
    finally:
        quiet.remove(pending.path)


def test_announce_backs_off_when_record_changed_or_updating(tmp_path, monkeypatch):
    _clock_at(monkeypatch, "2026-12-12T10:06:00Z")
    _write_source_record(tmp_path, state=source.DONE, at="2026-12-12T10:00:00Z",
                         commit="1" * 40)
    start_stamp = quiet.record_stamp(prefix=tmp_path)

    # Commit changed after start.
    _write_source_record(tmp_path, state=source.DONE, at="2026-12-12T10:10:00Z",
                         commit="2" * 40)
    assert quiet.announce("verdict", start_stamp, round_name="proj-a/r",
                          prefix=tmp_path) is None
    assert quiet.live_tickets() == []

    # Hand update already in progress when process started (state == updating).
    _write_source_record(tmp_path, state=source.UPDATING, at="2026-12-12T10:10:00Z",
                         commit="2" * 40)
    updating_start = quiet.record_stamp(prefix=tmp_path)
    assert quiet.announce("check", updating_start, round_name="proj-a/r", stage="B1",
                          prefix=tmp_path) is None
    assert quiet.live_tickets() == []

    # Corrupt record after readable start backs off too.
    source.record_path(tmp_path).write_text("{corrupt", encoding="utf-8")
    assert quiet.announce("check", start_stamp, round_name="proj-a/r", stage="B1",
                          prefix=tmp_path) is None
    assert quiet.live_tickets() == []


def test_look_refuses_where_announce_would_and_writes_no_ticket(tmp_path, monkeypatch):
    _write_source_record(tmp_path)
    stamp = quiet.record_stamp(prefix=tmp_path)

    quiet.look(stamp, prefix=tmp_path)
    assert not quiet.holders_dir().exists()

    pending = quiet.write_pending(["echo", "updating"])
    with pytest.raises(quiet.Blocked):
        quiet.look(stamp, prefix=tmp_path)
    ticket = quiet.write_ticket("finish")
    with quiet.passing(ticket):
        quiet.look(stamp, prefix=tmp_path)  # the update waits for that ticket
    quiet.remove(ticket.path)
    quiet.remove(pending.path)

    _write_source_record(tmp_path, commit="2" * 40)
    with pytest.raises(quiet.Blocked):
        quiet.look(stamp, prefix=tmp_path)


def test_wait_clear_waits_out_live_pending_and_updating_record(tmp_path, monkeypatch):
    _clock_at(monkeypatch, "2026-12-12T10:06:00Z")
    _write_source_record(tmp_path, state=source.UPDATING)
    pending = quiet.write_pending(["sync"])
    sleeps: list[float] = []

    def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) == 1:
            quiet.remove(pending.path)
        elif len(sleeps) == 2:
            _write_source_record(tmp_path, state=source.DONE, at="2026-12-12T10:20:00Z",
                                 commit="3" * 40)

    monkeypatch.setattr(quiet, "_sleep", fake_sleep)
    quiet.wait_clear(prefix=tmp_path)
    assert sleeps == [quiet.POLL_S, quiet.POLL_S]


# -- a stalled update: an updating record no running update writes ---------------------

SINCE = "2026-12-12T10:05:00Z"


def _updating_stamp(since: str | None = SINCE) -> quiet.RecordStamp:
    return quiet.RecordStamp(source.UPDATING, "2026-12-12T10:00:00Z", ("a" * 40,),
                             since=since)


def test_stalled_update_reads_updating_as_failed_from_the_doctors_limit(tmp_path):
    limit = source.UPDATE_STALE_S
    started = _epoch(SINCE)
    stamp = _updating_stamp()
    assert quiet.stalled_update(stamp, prefix=tmp_path, now=started) is None
    assert quiet.stalled_update(stamp, prefix=tmp_path, now=started + limit - 1) is None
    stalled = quiet.stalled_update(stamp, prefix=tmp_path, now=started + limit)
    assert stalled == quiet.Stalled(path=source.record_path(tmp_path), since=SINCE,
                                    age_s=limit)
    # Ahead of the clock by the limit or less counts as age 0; by more, it is stalled.
    assert quiet.stalled_update(stamp, prefix=tmp_path, now=started - limit) is None
    ahead = quiet.stalled_update(stamp, prefix=tmp_path, now=started - limit - 1)
    assert ahead is not None and ahead.age_s == -(limit + 1)
    # A since that doesn't read, or none at all, is stalled.
    for since in ("yesterday", None):
        found = quiet.stalled_update(_updating_stamp(since), prefix=tmp_path, now=started)
        assert found is not None and found.age_s is None and found.since == since
    # Only an updating record can be stalled.
    for state in (source.DONE, source.FAILED, "unreadable"):
        other = quiet.RecordStamp(state, "2026-12-12T10:00:00Z", ("a" * 40,), since=SINCE)
        assert quiet.stalled_update(other, prefix=tmp_path, now=started + 2 * limit) is None
    assert quiet.stalled_update(None, prefix=tmp_path, now=started + 2 * limit) is None


def test_record_stamp_keeps_since_but_never_compares_it(tmp_path):
    _write_source_record(tmp_path, state=source.UPDATING, since=SINCE)
    stamp = quiet.record_stamp(prefix=tmp_path)
    assert stamp is not None and stamp.since == SINCE
    assert stamp == _updating_stamp("2026-12-12T11:00:00Z")
    _write_source_record(tmp_path)
    assert quiet.record_stamp(prefix=tmp_path).since is None


def test_announce_works_on_a_stalled_record_and_says_so_once(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(quiet, "_told", set())
    _clock_at(monkeypatch, SINCE, plus_s=11 * 60)
    path = _write_source_record(tmp_path, state=source.UPDATING, since=SINCE)
    start_stamp = quiet.record_stamp(prefix=tmp_path)

    first = quiet.announce("check", start_stamp, round_name="proj-a/r", stage="B1",
                           prefix=tmp_path)
    assert first is not None and first.path.is_file()
    quiet.remove(first.path)
    second = quiet.announce("land", start_stamp, repo="proj-a", prefix=tmp_path)
    assert second is not None
    quiet.remove(second.path)

    lines = capsys.readouterr().err.splitlines()
    assert len(lines) == 1, lines
    assert str(path) in lines[0] and times.moment(SINCE) in lines[0] and "11m ago" in lines[0]
    assert "failed" in lines[0]


def test_announce_says_a_since_ahead_or_unreadable(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(quiet, "_told", set())
    _clock_at(monkeypatch, SINCE, plus_s=-(source.UPDATE_STALE_S + 60))
    _write_source_record(tmp_path, state=source.UPDATING, since=SINCE)
    ticket = quiet.announce("finish", quiet.record_stamp(prefix=tmp_path),
                            prefix=tmp_path)
    assert ticket is not None
    quiet.remove(ticket.path)
    assert "11m ahead of this machine's clock" in capsys.readouterr().err

    _write_source_record(tmp_path, state=source.UPDATING, since="soon")
    ticket = quiet.announce("finish", quiet.record_stamp(prefix=tmp_path),
                            prefix=tmp_path)
    assert ticket is not None
    quiet.remove(ticket.path)
    assert "a since that doesn't read ('soon')" in capsys.readouterr().err


def test_a_young_updating_record_still_holds_announce(tmp_path, monkeypatch):
    _clock_at(monkeypatch, SINCE, plus_s=source.UPDATE_STALE_S - 1)
    _write_source_record(tmp_path, state=source.UPDATING, since=SINCE)
    start_stamp = quiet.record_stamp(prefix=tmp_path)
    assert quiet.announce("check", start_stamp, prefix=tmp_path) is None
    assert quiet.live_tickets() == []


def test_a_live_pending_holds_announce_whatever_the_records_age(tmp_path, monkeypatch):
    _clock_at(monkeypatch, SINCE, plus_s=3 * source.UPDATE_STALE_S)
    _write_source_record(tmp_path, state=source.UPDATING, since=SINCE)
    start_stamp = quiet.record_stamp(prefix=tmp_path)
    pending = quiet.write_pending(["sync"])
    try:
        assert quiet.announce("verdict", start_stamp, prefix=tmp_path) is None
        assert quiet.live_tickets() == []
    finally:
        quiet.remove(pending.path)


def test_a_record_that_stalled_after_the_start_still_starts_the_process_again(
        tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(quiet, "_told", set())
    _clock_at(monkeypatch, SINCE, plus_s=11 * 60)
    _write_source_record(tmp_path)
    start_stamp = quiet.record_stamp(prefix=tmp_path)
    _write_source_record(tmp_path, state=source.UPDATING, since=SINCE)
    assert quiet.announce("check", start_stamp, prefix=tmp_path) is None
    # It doesn't wait for the stalled record, and the fresh process works on.
    quiet.wait_clear(prefix=tmp_path, poll_s=0.01)
    fresh = quiet.announce("check", quiet.record_stamp(prefix=tmp_path), prefix=tmp_path)
    assert fresh is not None
    quiet.remove(fresh.path)
    assert len(capsys.readouterr().err.splitlines()) == 1


def test_wait_clear_stops_waiting_once_the_record_stalls(tmp_path, monkeypatch):
    now = _clock_at(monkeypatch, SINCE, plus_s=8 * 60)
    _write_source_record(tmp_path, state=source.UPDATING, since=SINCE)
    sleeps: list[float] = []

    def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        now[0] += seconds

    monkeypatch.setattr(quiet, "_sleep", fake_sleep)
    quiet.wait_clear(prefix=tmp_path, poll_s=30.0)
    assert sleeps == [30.0] * 4
    assert now[0] == _epoch(SINCE) + source.UPDATE_STALE_S


def test_wait_clear_waits_out_a_live_pending_over_a_stalled_record(tmp_path, monkeypatch):
    _clock_at(monkeypatch, SINCE, plus_s=3 * source.UPDATE_STALE_S)
    _write_source_record(tmp_path, state=source.UPDATING, since=SINCE)
    pending = quiet.write_pending(["sync"])
    sleeps: list[float] = []

    def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) == 3:
            quiet.remove(pending.path)

    monkeypatch.setattr(quiet, "_sleep", fake_sleep)
    quiet.wait_clear(prefix=tmp_path)
    assert sleeps == [quiet.POLL_S] * 3


# -- moxi rounds quiet: patience, pending, give-up, exit code and lock -------------------

def test_quiet_runs_command_immediately_when_no_tickets_and_clears_pending(tmp_path):
    seen = tmp_path / "seen.json"
    probe = (
        "import json, sys\n"
        "from pathlib import Path\n"
        "from moxi_rounds import quiet\n"
        "pending = quiet.live_pending()\n"
        f"Path({str(seen)!r}).write_text(json.dumps({{"
        "'has_pending': pending is not None, "
        "'command': list(pending.command) if pending else None, "
        "'args': sys.argv[1:]}), encoding='utf-8')\n"
        "sys.exit(0)\n"
    )
    code = main(["quiet", "--", PY, "-c", probe, "--flag-for-child", "val"])
    assert code == 0
    assert quiet.read_pending() is None
    data = json.loads(seen.read_text(encoding="utf-8"))
    assert data["has_pending"] is True
    assert data["command"][:2] == [PY, "-c"]
    assert data["args"] == ["--flag-for-child", "val"]


def test_quiet_returns_commands_nonzero_exit_code_and_clears_pending():
    code = main(["quiet", "--", PY, "-c", "import sys; sys.exit(42)"])
    assert code == 42
    assert quiet.read_pending() is None


def test_quiet_waits_patience_without_pending_then_writes_pending_every_5s(monkeypatch):
    now, sleeps = _fake_clock(monkeypatch)
    ticket = quiet.write_ticket("check", round_name="proj-a/r", stage="B1")
    pending_seen_at: list[tuple[float, bool]] = []

    orig_live = quiet.live_tickets

    def spy_live(*, env=None, prune_dead: bool = True):
        pending_seen_at.append((now[0] - 1000.0, quiet.live_pending(env=env) is not None))
        # Release the ticket 10 seconds after patience (1 min = 60 s) expired.
        if now[0] - 1000.0 >= 70.0 and ticket.path.exists():
            quiet.remove(ticket.path)
        return orig_live(env=env, prune_dead=prune_dead)

    monkeypatch.setattr(quiet, "live_tickets", spy_live)
    ran: list[list[str]] = []
    monkeypatch.setattr(quiet, "_run_command", lambda cmd: (ran.append(list(cmd)), 0)[1])

    code = quiet.run(["update-cmd"], patience_minutes=1.0, give_up_minutes=5.0)
    assert code == 0
    assert ran == [["update-cmd"]]
    assert quiet.read_pending() is None

    # Every read during patience (before t=60) saw NO pending.json.
    before_patience = [has_p for elapsed, has_p in pending_seen_at if elapsed < 60.0]
    assert before_patience and not any(before_patience)
    # After patience expired (t>=60), pending.json was written BEFORE the reads.
    after_patience = [has_p for elapsed, has_p in pending_seen_at if elapsed >= 60.0]
    assert after_patience and all(after_patience[-2:])
    # Polls use 5-second intervals.
    assert sleeps and all(step == quiet.POLL_S for step in sleeps)


def test_quiet_exits_75_at_give_up_naming_live_tickets_and_removes_pending(
        monkeypatch, capsys):
    _fake_clock(monkeypatch)
    ticket = quiet.write_ticket("finish", round_name="proj-a/demo", stage="B3")
    ran = []
    monkeypatch.setattr(quiet, "_run_command", lambda cmd: (ran.append(cmd), 0)[1])
    try:
        code = main(["quiet", "--patience-minutes", "1", "--give-up-minutes", "2",
                     "--", "never-runs"])
    finally:
        quiet.remove(ticket.path)

    assert code == 75
    assert ran == []
    assert quiet.read_pending() is None
    err = capsys.readouterr().err
    assert "finish proj-a/demo B3" in err
    assert f"pid {os.getpid()}" in err


def test_quiet_clears_dead_pending_left_by_crashed_run_before_patience(monkeypatch):
    _fake_clock(monkeypatch)
    who = quiet.own_process()
    quiet.pending_file().parent.mkdir(parents=True, exist_ok=True)
    quiet.pending_file().write_text(json.dumps({
        "pid": who.pid,
        "started": who.started - 500.0,
        "since": "2026-12-12T08:00:00Z",
        "command": ["crashed"],
    }), encoding="utf-8")

    ticket = quiet.write_ticket("verdict", round_name="proj-a/r")
    observed_during_patience: list[bool] = []
    orig_live = quiet.live_tickets

    def spy_live(*, env=None, prune_dead: bool = True):
        if len(observed_during_patience) == 0:
            observed_during_patience.append(quiet.pending_file(env).exists())
            quiet.remove(ticket.path)
            return orig_live(env=env, prune_dead=prune_dead)
        return orig_live(env=env, prune_dead=prune_dead)

    monkeypatch.setattr(quiet, "live_tickets", spy_live)
    monkeypatch.setattr(quiet, "_run_command", lambda _cmd: 0)
    assert quiet.run(["ok"], patience_minutes=1.0, give_up_minutes=2.0) == 0
    assert observed_during_patience == [False]


def test_the_command_starts_with_a_copy_of_this_process_s_env(monkeypatch):
    given = []

    def started(argv, **how):
        given.append(how)
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setenv("ROUNDS_MADE_UP_VALUE", "kept")
    monkeypatch.setattr(quiet.subprocess, "run", started)
    assert quiet._run_command(["madeupprog", "--go"]) == 0
    [how] = given
    assert isinstance(how["env"], dict)
    assert how["env"] == dict(os.environ)
    assert how["env"]["ROUNDS_MADE_UP_VALUE"] == "kept"


def test_quiet_cli_refuses_missing_command_or_bad_minutes(capsys):
    assert main(["quiet"]) == 2
    assert main(["quiet", "--"]) == 2
    assert main(["quiet", "--patience-minutes", "-1", "--", "true"]) == 2
    assert main(["quiet", "--give-up-minutes", "-5", "--", "true"]) == 2
    assert main(["quiet", "--patience-minutes", "nan", "--", "true"]) == 2
    capsys.readouterr()


def test_quiet_command_not_found_removes_pending_and_exits_1(capsys):
    code = main(["quiet", "--", "no-such-moxi-quiet-command-xyz"])
    assert code == 1
    assert quiet.read_pending() is None
    assert "could not run" in capsys.readouterr().err


def test_second_quiet_waits_behind_first_on_quiet_lock(tmp_path):
    first_started = tmp_path / "first-started"
    release_first = tmp_path / "release-first"
    order_log = tmp_path / "order.log"

    first_cmd = (
        "import time\n"
        "from pathlib import Path\n"
        f"with open({str(order_log)!r}, 'a', encoding='utf-8') as fh:\n"
        "    fh.write('first-start\\n')\n"
        f"Path({str(first_started)!r}).write_text('1', encoding='utf-8')\n"
        f"while not Path({str(release_first)!r}).exists():\n"
        "    time.sleep(0.02)\n"
        f"with open({str(order_log)!r}, 'a', encoding='utf-8') as fh:\n"
        "    fh.write('first-end\\n')\n"
    )
    second_cmd = (
        f"with open({str(order_log)!r}, 'a', encoding='utf-8') as fh:\n"
        "    fh.write('second-run\\n')\n"
    )

    runner = "import sys; from moxi_rounds.cli import main; sys.exit(main(sys.argv[1:]))"
    first = subprocess.Popen(
        [PY, "-c", runner, "quiet", "--", PY, "-c", first_cmd],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=_child_env())
    second = None
    try:
        assert _wait_for(first_started.is_file), "first quiet did not start command"
        second = subprocess.Popen(
            [PY, "-c", runner, "quiet", "--", PY, "-c", second_cmd],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=_child_env())
        # Give second a moment to block on quiet.lock; it must not run while first holds it.
        time.sleep(0.25)
        assert second.poll() is None
        assert order_log.read_text(encoding="utf-8").splitlines() == ["first-start"]

        release_first.write_text("go", encoding="utf-8")
        assert first.wait(timeout=15) == 0
        assert second.wait(timeout=15) == 0
    finally:
        release_first.write_text("go", encoding="utf-8")
        for proc_obj in (first, second):
            if proc_obj is not None and proc_obj.poll() is None:
                proc_obj.kill()
                proc_obj.wait(timeout=5)

    assert order_log.read_text(encoding="utf-8").splitlines() == [
        "first-start", "first-end", "second-run"]
    assert quiet.read_pending() is None


# -- write-then-read mutual-exclusion proofs ---------------------------------------------

def test_quiet_re_reads_tickets_after_writing_pending_catching_a_late_ticket(monkeypatch):
    """Even when Phase 1 sees no live tickets, quiet writes pending.json first and then
    performs a fresh read of holders/, so a ticket written in the gap is caught."""
    _fake_clock(monkeypatch)
    late_ticket: list[quiet.Ticket] = []
    real_write_pending = quiet.write_pending
    real_live_tickets = quiet.live_tickets
    reads_after_pending = [0]

    def write_pending_after_late_ticket(command, *, env=None):
        # Simulate a gated process writing its ticket right before pending.json lands.
        late_ticket.append(quiet.write_ticket("check", round_name="proj-a/gap", stage="B1",
                                              env=env))
        return real_write_pending(command, env=env)

    def live_tickets_tracking(*, env=None, prune_dead: bool = True):
        found = real_live_tickets(env=env, prune_dead=prune_dead)
        if quiet.live_pending(env=env) is not None:
            reads_after_pending[0] += 1
            if reads_after_pending[0] == 2 and late_ticket:
                quiet.remove(late_ticket[0].path)
                return []
        return found

    monkeypatch.setattr(quiet, "write_pending", write_pending_after_late_ticket)
    monkeypatch.setattr(quiet, "live_tickets", live_tickets_tracking)
    ran = []
    monkeypatch.setattr(quiet, "_run_command", lambda cmd: (ran.append(cmd), 0)[1])

    assert quiet.run(["sync"], patience_minutes=30.0, give_up_minutes=60.0) == 0
    assert reads_after_pending[0] == 2
    assert ran == [["sync"]]


@pytest.mark.parametrize("order", [
    ("Wq", "Rq", "Wg", "Rg"),
    ("Wg", "Rg", "Wq", "Rq"),
    ("Wq", "Wg", "Rq", "Rg"),
    ("Wg", "Wq", "Rg", "Rq"),
])
def test_every_write_then_read_interleaving_prevents_both_sides_missing(
        order, monkeypatch):
    """For every legal interleaving of {Wq < Rq} and {Wg < Rg}, at least one side sees
    the other, the gated work and the quiet command never overlap, and neither deadlocks."""
    # Use a short real poll so threads coordinate cleanly without hanging.
    step_events = {name: threading.Event() for name in order}
    order_pos = {name: idx for idx, name in enumerate(order)}
    log_events: list[str] = []
    log_lock = threading.Lock()
    active_gated = threading.Event()
    overlap_detected = threading.Event()
    gated_done = threading.Event()

    def await_turn(step: str) -> None:
        idx = order_pos[step]
        if idx > 0:
            assert step_events[order[idx - 1]].wait(timeout=10.0), f"stalled before {step}"

    def finish_turn(step: str) -> None:
        with log_lock:
            log_events.append(step)
        step_events[step].set()

    real_write_pending = quiet.write_pending
    real_live_tickets = quiet.live_tickets
    real_write_ticket = quiet.write_ticket
    real_live_pending = quiet.live_pending
    rq_first = [True]

    def hook_write_pending(command, *, env=None):
        await_turn("Wq")
        pending = real_write_pending(command, env=env)
        finish_turn("Wq")
        return pending

    def hook_live_tickets(*, env=None, prune_dead: bool = True):
        # Only gate the first post-pending read (Rq); Phase 1 runs with patience=0 so
        # Phase 1 only checks once if a ticket exists, or exits immediately if empty.
        if quiet.pending_file(env).exists() and rq_first[0]:
            rq_first[0] = False
            await_turn("Rq")
            found = real_live_tickets(env=env, prune_dead=prune_dead)
            finish_turn("Rq")
            return found
        return real_live_tickets(env=env, prune_dead=prune_dead)

    def hook_write_ticket(verb, *, round_name=None, stage=None, repo=None, env=None):
        await_turn("Wg")
        ticket = real_write_ticket(verb, round_name=round_name, stage=stage, repo=repo,
                                   env=env)
        finish_turn("Wg")
        return ticket

    def hook_live_pending(*, env=None):
        await_turn("Rg")
        found = real_live_pending(env=env)
        finish_turn("Rg")
        return found

    def fake_command(_command) -> int:
        assert step_events["Rg"].wait(timeout=10.0), "gated side did not finish Rg"
        if active_gated.is_set():
            overlap_detected.set()
        return 0

    monkeypatch.setattr(quiet, "write_pending", hook_write_pending)
    monkeypatch.setattr(quiet, "live_tickets", hook_live_tickets)
    monkeypatch.setattr(quiet, "write_ticket", hook_write_ticket)
    monkeypatch.setattr(quiet, "live_pending", hook_live_pending)
    monkeypatch.setattr(quiet, "_run_command", fake_command)

    results: dict[str, object] = {}

    def run_quiet_side() -> None:
        results["quiet"] = quiet.run(["sync"], patience_minutes=0.0,
                                     give_up_minutes=1.0, poll_s=0.01)

    def run_gated_side() -> None:
        ticket = quiet.announce("check", None, round_name="proj-a/race", stage="B1")
        if ticket is not None:
            active_gated.set()
            # Ensure Rq has had its turn before the gated work finishes.
            step_events["Rq"].wait(timeout=10.0)
            active_gated.clear()
            quiet.remove(ticket.path)
            results["gated"] = "worked"
        else:
            results["gated"] = "backed-off"
        gated_done.set()

    q_thread = threading.Thread(target=run_quiet_side)
    g_thread = threading.Thread(target=run_gated_side)
    q_thread.start()
    g_thread.start()
    q_thread.join(timeout=15.0)
    g_thread.join(timeout=15.0)

    assert not q_thread.is_alive() and not g_thread.is_alive()
    assert results["quiet"] == 0
    assert not overlap_detected.is_set()
    assert log_events == list(order)
    if order[0] == "Wq" or order == ("Wg", "Wq", "Rg", "Rq"):
        # Pending landed before Rg ran, so the gated process MUST back off.
        assert results["gated"] == "backed-off"
    else:
        # Wg -> Rg completed before Wq, so gated worked and quiet waited until it ended.
        assert results["gated"] == "worked"


def test_concurrent_processes_never_overlap_gated_work_with_quiet_command(tmp_path):
    """Real concurrent gated processes and a real `moxi rounds quiet` process race over
    repeated passes; gated work and the quiet command never overlap on disk."""
    active_gated_dir = tmp_path / "active-gated"
    active_gated_dir.mkdir()
    quiet_running = tmp_path / "quiet-running"
    overlaps = tmp_path / "overlaps.log"
    go = tmp_path / "go"

    gated_worker = (
        "import os, sys, time\n"
        "from pathlib import Path\n"
        "from moxi_rounds import quiet\n"
        f"go = Path({str(go)!r})\n"
        f"active_dir = Path({str(active_gated_dir)!r})\n"
        f"quiet_flag = Path({str(quiet_running)!r})\n"
        f"overlaps = Path({str(overlaps)!r})\n"
        "while not go.exists():\n"
        "    time.sleep(0.005)\n"
        "marker = active_dir / f'{os.getpid()}.run'\n"
        "for _ in range(8):\n"
        "    ticket = quiet.announce('check', None, round_name='proj-a/race', stage='B1')\n"
        "    if ticket is None:\n"
        "        quiet.wait_clear(poll_s=0.01)\n"
        "        continue\n"
        "    try:\n"
        "        marker.write_text('1', encoding='utf-8')\n"
        "        if quiet_flag.exists():\n"
        "            with open(overlaps, 'a', encoding='utf-8') as fh:\n"
        "                fh.write('gated-saw-quiet\\n')\n"
        "        time.sleep(0.02)\n"
        "        if quiet_flag.exists():\n"
        "            with open(overlaps, 'a', encoding='utf-8') as fh:\n"
        "                fh.write('gated-end-saw-quiet\\n')\n"
        "    finally:\n"
        "        marker.unlink(missing_ok=True)\n"
        "        quiet.remove(ticket.path)\n"
    )
    quiet_cmd = (
        "import time\n"
        "from pathlib import Path\n"
        f"active_dir = Path({str(active_gated_dir)!r})\n"
        f"quiet_flag = Path({str(quiet_running)!r})\n"
        f"overlaps = Path({str(overlaps)!r})\n"
        "quiet_flag.write_text('1', encoding='utf-8')\n"
        "try:\n"
        "    for _ in range(5):\n"
        "        if any(active_dir.iterdir()):\n"
        "            with open(overlaps, 'a', encoding='utf-8') as fh:\n"
        "                fh.write('quiet-saw-gated\\n')\n"
        "        time.sleep(0.01)\n"
        "finally:\n"
        "    quiet_flag.unlink(missing_ok=True)\n"
    )
    quiet_driver = (
        "import sys, time\n"
        "from pathlib import Path\n"
        "from moxi_rounds import quiet\n"
        f"go = Path({str(go)!r})\n"
        "while not go.exists():\n"
        "    time.sleep(0.005)\n"
        "for _ in range(3):\n"
        f"    code = quiet.run([{PY!r}, '-c', {quiet_cmd!r}], patience_minutes=0.0, "
        "give_up_minutes=1.0, poll_s=0.01)\n"
        "    if code != 0:\n"
        "        sys.exit(code)\n"
    )

    procs = [
        subprocess.Popen([PY, "-c", gated_worker], stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, env=_child_env()),
        subprocess.Popen([PY, "-c", gated_worker], stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, env=_child_env()),
        subprocess.Popen([PY, "-c", quiet_driver], stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, env=_child_env()),
    ]
    try:
        go.write_text("start", encoding="utf-8")
        for one in procs:
            out, err = one.communicate(timeout=30)
            assert one.returncode == 0, err.decode(errors="replace") + out.decode(errors="replace")
    finally:
        for one in procs:
            if one.poll() is None:
                one.kill()
                one.wait(timeout=5)

    assert not overlaps.exists(), overlaps.read_text(encoding="utf-8")
    assert quiet.live_tickets() == []
    assert quiet.read_pending() is None
