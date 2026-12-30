"""The shared usage-command runner: a fake reader driven through a fake
`moxi.proc.run`, so no test starts a real harness. The interrupt case runs
small Python children of the test's own through the real `moxi.proc.run`.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from moxi_usage import limits as limits_mod
from moxi_usage import limit_commands, readings
from moxi_usage.cli import limits_lines
from moxi_usage.connector import answer as answer_mod
from moxi_usage.limit_commands import CommandRead, Decoded, Reader, Refusal
from moxi_usage.limits import Row
from moxi_usage.readings import Reading

NOW = 1793400000.0


class _Flag:
    def __init__(self):
        self.on = False

    def is_set(self):
        return self.on

    def mark(self):
        self.on = True


def decode(stdout, *, observed_at, usage_account_id, source_root):
    text = stdout.decode() if isinstance(stdout, bytes) else stdout
    if "empty" in text:
        return Decoded()
    return Decoded(
        readings=(Reading("grok", "credits", 10080, "weekly", 42.0,
                          observed_at + 3600, observed_at, "grok-usage"),),
        left_out=("bucket-9",) if "partial" in text else ())


def reader(**overrides):
    base = dict(harness="grok", args=("usage", "--json"), min_version=(1, 0, 0),
                pull_after_key="limits.codex_pull_after_s",
                switch_key="limits.pull_fake", source="grok-usage", decode=decode,
                program="fakeprog", extra_env={"EXTRA_MARK": "1"},
                extra_flags=("--reader-flag",), drop_env=("DROP_MARK",),
                refusals=(Refusal(phrase="not signed in", outcome="signed-out"),),
                refusal_reasons={"signed-out": "fakeprog usage says it is not signed in"})
    base.update(overrides)
    return Reader(**base)


@pytest.fixture
def fake_run(monkeypatch, tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    prog = bin_dir / "fakeprog"
    prog.write_text("", encoding="utf-8")
    prog.chmod(0o755)
    exe = bin_dir / "fakeprog.exe"
    exe.write_text("", encoding="utf-8")
    calls = []
    script = {"version": b"fakeprog 2.3.4\n", "usage": b"fine",
              "version_exc": None, "usage_exc": None, "usage_code": 0,
              "usage_stderr": b""}

    def run(argv, *, timeout_s, env=None, cwd=None, leave_tree=False, on_start=None):
        calls.append({"argv": list(argv), "timeout_s": timeout_s, "env": env,
                      "cwd": cwd, "leave_tree": leave_tree})
        is_version = argv[1] == "--version"
        exc = script["version_exc"] if is_version else script["usage_exc"]
        if exc is not None:
            raise exc
        if is_version:
            return subprocess.CompletedProcess(argv, 0, script["version"], b"")
        return subprocess.CompletedProcess(argv, script["usage_code"],
                                           script["usage"], script["usage_stderr"])

    monkeypatch.setattr(limit_commands.proc, "run", run)
    monkeypatch.setenv("PATH", str(bin_dir))
    env = dict(os.environ)
    env["PATH"] = str(bin_dir)
    env["DROP_MARK"] = "gone"
    return {"calls": calls, "script": script, "env": env}


def read(fake, **kw):
    return limit_commands.read_one(
        reader(**kw.pop("reader_kw", {})), usage_account_id="grok",
        source_root="/example/grok", now=NOW, days=8, env=fake["env"])


def test_ok_stores_reading_and_passes_env_flags_and_cwd(fake_run):
    result = read(fake_run)
    assert result.outcome == "ok" and result.version == "2.3.4"
    assert result.version_ok is True and result.added == 1
    version_call, usage_call = fake_run["calls"]
    assert version_call["argv"][1:] == ["--version"]
    assert usage_call["argv"][1:] == ["usage", "--json", "--reader-flag"]
    for call in fake_run["calls"]:
        assert call["leave_tree"] is True
        assert call["env"]["EXTRA_MARK"] == "1"
        assert "DROP_MARK" not in call["env"]
        assert Path(call["cwd"]).name == "commands"
    conn = readings.open_store(fake_run["env"])
    try:
        rows = conn.execute("SELECT harness, source, used_percent FROM readings").fetchall()
    finally:
        conn.close()
    assert rows == [("grok", "grok-usage", 42.0)]


def test_partial_decode_notes_the_left_out_part(fake_run):
    fake_run["script"]["usage"] = b"partial"
    result = read(fake_run)
    assert result.ok and result.notes == ("fakeprog usage left out bucket-9",)


def test_not_installed(fake_run):
    fake_run["env"]["PATH"] = "/nonexistent-example"
    result = read(fake_run)
    assert result.outcome == "not-installed"
    assert result.reason == "Grok Build is not installed, or fakeprog is not on PATH"
    assert fake_run["calls"] == []


@pytest.mark.parametrize("script_key, outcome", [
    ("version_exc_timeout", "version-timed-out"),
])
def test_version_timed_out(fake_run, script_key, outcome):
    fake_run["script"]["version_exc"] = subprocess.TimeoutExpired(["x"], 5)
    result = read(fake_run)
    assert result.outcome == outcome
    assert "did not answer within 5 seconds" in result.reason


def test_version_not_started(fake_run):
    fake_run["script"]["version_exc"] = FileNotFoundError("no")
    assert read(fake_run).outcome == "version-not-started"


def test_version_unread(fake_run):
    fake_run["script"]["version"] = b"no version here\n"
    result = read(fake_run)
    assert result.outcome == "version-unread"


def test_too_old_names_the_version(fake_run):
    fake_run["script"]["version"] = b"fakeprog 0.9.9\n"
    result = read(fake_run)
    assert result.outcome == "too-old" and result.version == "0.9.9"
    assert result.version_ok is False
    assert "0.9.9 is older than 1.0.0" in result.reason
    assert len(fake_run["calls"]) == 1


def test_usage_not_started(fake_run):
    fake_run["script"]["usage_exc"] = FileNotFoundError("no")
    assert read(fake_run).outcome == "not-started"


def test_usage_timed_out(fake_run):
    fake_run["script"]["usage_exc"] = subprocess.TimeoutExpired(["x"], 10)
    result = read(fake_run)
    assert result.outcome == "timed-out"
    assert "within 10 seconds" in result.reason


def test_usage_failed_names_exit_code(fake_run):
    fake_run["script"]["usage_code"] = 3
    result = read(fake_run)
    assert result.outcome == "failed" and result.exit_code == 3
    assert "exited 3" in result.reason


def test_usage_refusal_by_name(fake_run):
    fake_run["script"]["usage_code"] = 1
    fake_run["script"]["usage_stderr"] = b"error: not signed in here"
    result = read(fake_run)
    assert result.outcome == "signed-out"
    assert result.reason == "fakeprog usage says it is not signed in"


def test_unsupported_when_nothing_decodes(fake_run):
    fake_run["script"]["usage"] = b"empty"
    assert read(fake_run).outcome == "unsupported"


def test_decoder_exception_is_unsupported(fake_run):
    def boom(stdout, **kw):
        raise ValueError("shh secret-token")

    result = read(fake_run, reader_kw={"decode": boom})
    assert result.outcome == "unsupported"


def test_claim_between_two_callers():
    conn = readings.open_store()
    try:
        assert readings.claim_command_read(conn, usage_account_id="grok",
                                           harness="grok", now=NOW, after_s=600)
        assert not readings.claim_command_read(conn, usage_account_id="grok",
                                               harness="grok", now=NOW + 10,
                                               after_s=600)
        assert readings.claim_command_read(conn, usage_account_id="grok",
                                           harness="grok", now=NOW + 601, after_s=600)
    finally:
        conn.close()


def test_command_reads_migration_on_an_existing_store():
    path = readings.path()
    from moxi.store import connect, migrate

    conn = connect(path)
    try:
        migrate(conn, readings.STEPS[:-1])
    finally:
        conn.close()
    conn = readings.open_store()
    try:
        names = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
    finally:
        conn.close()
    assert "command_reads" in names


def test_switch_and_period_settings():
    fake = reader()
    assert limit_commands.is_on(fake, {"limits.pull_fake": False}) is False
    assert limit_commands.is_on(fake, {}) is True
    assert limit_commands.pull_after_s(fake, {"limits.codex_pull_after_s": 30}) == 30.0


@pytest.fixture
def installed_reader(monkeypatch, fake_run):
    monkeypatch.setattr(limit_commands, "READERS", (reader(),))
    monkeypatch.setattr(limits_mod, "_turns_available", lambda _settings: True)
    return fake_run


def test_limits_runs_a_due_reader_once(installed_reader):
    first = limits_mod.limits(harness="grok", now=NOW)
    assert len(installed_reader["calls"]) == 2
    row = next(r for r in first.rows if r.harness == "grok")
    assert row.used_percent == 42.0
    second = limits_mod.limits(harness="grok", now=NOW + 10)
    assert len(installed_reader["calls"]) == 2
    assert next(r for r in second.rows if r.harness == "grok").used_percent == 42.0


def test_limits_runs_the_version_check_again_on_a_second_due_read(installed_reader):
    limits_mod.limits(harness="grok", now=NOW)
    assert len(installed_reader["calls"]) == 2
    limits_mod.limits(harness="grok", now=NOW + 3600)
    assert len(installed_reader["calls"]) == 4
    assert installed_reader["calls"][2]["argv"][1:] == ["--version"]


def test_limits_no_pull_runs_nothing(installed_reader):
    result = limits_mod.limits(harness="grok", now=NOW, pull=False)
    assert installed_reader["calls"] == []
    assert next(r for r in result.rows if r.harness == "grok").state == "unavailable"


def test_limits_failed_read_holds_and_notes_a_stored_reading(installed_reader):
    put = limits_mod.limits(harness="grok", now=NOW)
    assert put.rows
    installed_reader["script"]["usage_code"] = 2
    later = NOW + 3600
    failed = limits_mod.limits(harness="grok", now=later)
    calls_after_failure = len(installed_reader["calls"])
    row = next(r for r in failed.rows if r.harness == "grok")
    assert row.used_percent == 42.0
    assert row.note is not None and "exited 2" in row.note
    again = limits_mod.limits(harness="grok", now=later + 10)
    assert len(installed_reader["calls"]) == calls_after_failure
    assert next(r for r in again.rows if r.harness == "grok").note is not None


def test_limits_turned_off_runs_and_claims_nothing(monkeypatch, fake_run):
    off = reader(switch_key="ceiling.enabled")
    monkeypatch.setattr(limit_commands, "READERS", (off,))
    monkeypatch.setattr(limits_mod, "_turns_available", lambda _settings: True)
    result = limits_mod.limits(harness="grok", now=NOW)
    assert fake_run["calls"] == []
    row = next(r for r in result.rows if r.harness == "grok")
    assert row.state == "unavailable" and "turned off" in row.reason
    conn = readings.open_store(fake_run["env"])
    try:
        assert readings.command_read(conn, usage_account_id="grok",
                                     harness="grok") is None
    finally:
        conn.close()


def test_limits_unavailable_row_carries_the_outcome_reason(installed_reader):
    installed_reader["script"]["usage_code"] = 5
    result = limits_mod.limits(harness="grok", now=NOW)
    row = next(r for r in result.rows if r.harness == "grok")
    assert row.state == "unavailable" and "exited 5" in row.reason


def test_disabled_window_reason():
    found = [Reading("grok", "credits", 10080, "weekly", None, None, NOW,
                     "grok-usage", None, None, json.dumps({"disabled": True}))]
    row = limits_mod.window_row("grok", found, now=NOW, projection_minutes=60)
    assert row.state == "unavailable"
    assert row.reason == ("the harness says this window does not apply now; "
                          "it applies again after the weekly reset")


def test_read_one_stopped_before_version_starts_nothing(fake_run):
    stopped = _Flag()
    stopped.mark()
    result = limit_commands.read_one(
        reader(), usage_account_id="grok", source_root="/example/grok",
        now=NOW, days=8, env=fake_run["env"], stopped=stopped)
    assert result.outcome == "interrupted"
    assert fake_run["calls"] == []


def test_read_one_stopped_between_version_and_usage_starts_no_usage(
        fake_run, monkeypatch):
    stopped = _Flag()
    calls = fake_run["calls"]
    fixture_run = limit_commands.proc.run

    def wrapping(argv, *, timeout_s, env=None, cwd=None, leave_tree=False,
                 on_start=None):
        out = fixture_run(argv, timeout_s=timeout_s, env=env, cwd=cwd,
                          leave_tree=leave_tree, on_start=on_start)
        if argv[1] == "--version":
            stopped.mark()
        return out

    monkeypatch.setattr(limit_commands.proc, "run", wrapping)
    result = limit_commands.read_one(
        reader(), usage_account_id="grok", source_root="/example/grok",
        now=NOW, days=8, env=fake_run["env"], stopped=stopped)
    assert result.outcome == "interrupted"
    assert len(calls) == 1


@pytest.mark.skipif(os.name == "nt", reason="a signal to this process is POSIX here")
def test_interrupt_before_command_starts_does_not_wait_for_its_deadline(tmp_path):
    pid_file = tmp_path / "grandchild.pid"

    def job(on_start, on_done):
        time.sleep(0.4)
        try:
            return limit_commands._run(
                [sys.executable, "-c", _SLEEPER, str(pid_file)], timeout_s=3.0,
                env=dict(os.environ), cwd=tmp_path, on_start=on_start)
        finally:
            on_done()

    previous = signal.signal(signal.SIGINT, signal.default_int_handler)
    timer = threading.Timer(0.1, lambda: os.kill(os.getpid(), signal.SIGINT))
    started_at = time.monotonic()
    timer.start()
    try:
        with pytest.raises(KeyboardInterrupt):
            limit_commands.run_due([job])
    finally:
        timer.cancel()
        signal.signal(signal.SIGINT, previous)
    elapsed = time.monotonic() - started_at
    if pid_file.exists():
        try:
            os.kill(int(pid_file.read_text(encoding="utf-8")),
                    getattr(signal, "SIGKILL", signal.SIGTERM))
        except OSError:
            pass
    assert elapsed < 2.0


def test_limits_interrupted_read_is_not_stored(installed_reader, monkeypatch):
    first = limits_mod.limits(harness="grok", now=NOW)
    assert next(r for r in first.rows if r.harness == "grok").used_percent == 42.0

    def interrupted(_reader, **kw):
        return CommandRead(harness="grok", outcome=limit_commands.INTERRUPTED)

    monkeypatch.setattr(limit_commands, "read_one", interrupted)
    later = limits_mod.limits(harness="grok", now=NOW + 3600)
    row = next(r for r in later.rows if r.harness == "grok")
    assert row.used_percent == 42.0 and row.note is None
    conn = readings.open_store(installed_reader["env"])
    try:
        stored = readings.command_read(conn, usage_account_id="grok", harness="grok")
    finally:
        conn.close()
    assert stored is not None and stored["outcome"] == "ok"
    assert stored["tried_at"] == NOW


def test_limits_store_error_from_command_read_becomes_a_reason(
        installed_reader, monkeypatch):
    def boom(*a, **kw):
        raise RuntimeError("store boom")

    monkeypatch.setattr(readings, "command_read", boom)
    result = limits_mod.limits(harness="grok", now=NOW)
    row = next(r for r in result.rows if r.harness == "grok")
    assert row.state == "unavailable" and "does not read" in row.reason


def test_limits_store_error_from_claim_becomes_a_reason(
        installed_reader, monkeypatch):
    def boom(*a, **kw):
        raise RuntimeError("store boom")

    monkeypatch.setattr(readings, "claim_command_read", boom)
    result = limits_mod.limits(harness="grok", now=NOW)
    row = next(r for r in result.rows if r.harness == "grok")
    assert row.state == "unavailable" and "does not read" in row.reason


def test_limits_process_root_error_becomes_a_reason(
        installed_reader, monkeypatch):
    def boom(*a, **kw):
        raise RuntimeError("root boom")

    monkeypatch.setattr(limits_mod, "_is_process_root", boom)
    result = limits_mod.limits(harness="grok", now=NOW)
    row = next(r for r in result.rows if r.harness == "grok")
    assert row.state == "unavailable" and "does not read" in row.reason


def test_limits_store_error_from_note_becomes_a_reason(
        installed_reader, monkeypatch):
    def boom(*a, **kw):
        raise RuntimeError("store boom")

    monkeypatch.setattr(readings, "note_command_read", boom)
    result = limits_mod.limits(harness="grok", now=NOW)
    row = next(r for r in result.rows if r.harness == "grok")
    assert row.used_percent == 42.0
    assert row.note is not None and "does not read" in row.note


def test_run_due_shuts_the_pool_down_when_a_job_raises():
    done = _Flag()

    def bad(on_start, on_done):
        raise RuntimeError("job boom")

    def slow(on_start, on_done):
        time.sleep(0.3)
        done.mark()
        return "slow"

    with pytest.raises(RuntimeError, match="job boom"):
        limit_commands.run_due([bad, slow])
    assert done.on


def test_limits_name_column_is_as_wide_as_the_longest_name():
    rows = (
        Row(harness="claude", limit_id="plan", label="7d", state="unavailable",
            reason="x", usage_account_id="claude", usage_account_name="claude"),
        Row(harness="antigravity", limit_id="credits", label="7d",
            state="unavailable", reason="x", usage_account_id="antigravity",
            usage_account_name="antigravity"),
    )
    result = limits_mod.Limits(now=NOW, rows=rows)
    lines = limits_lines(result)
    assert lines[0].startswith("claude       ")
    assert lines[1].startswith("antigravity ")


def test_connector_names_an_unknown_harness_by_its_display_name():
    row = {"harness": "antigravity", "limit": "credits", "window_minutes": 10080,
           "state": "unavailable", "why": answer_mod.WHY_NO_READING,
           "read_age_s": None}
    line = answer_mod.harness_text("antigravity", [row], history_days=8)
    assert line is not None and line.startswith("Antigravity: ")


#: Starts a grandchild, writes its pid to the file argv[1] names, whole (written beside it
#: and moved into place, so a reader that finds the file finds the number), and sleeps.
_SLEEPER = (
    "import os, subprocess, sys, time\n"
    "grand = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])\n"
    "part = sys.argv[1] + '.part'\n"
    "with open(part, 'w') as fh:\n"
    "    fh.write(str(grand.pid))\n"
    "os.replace(part, sys.argv[1])\n"
    "time.sleep(30)\n"
)


@pytest.mark.skipif(os.name == "nt", reason="a signal to this process is POSIX here; "
                                             "the callback case below covers Windows")
def test_interrupt_ends_only_the_running_command(tmp_path):
    previous = signal.signal(signal.SIGINT, signal.default_int_handler)
    pid_file = tmp_path / "grandchild.pid"
    started = {}

    def job(on_start, on_done):
        def named(started_id):
            started["id"] = started_id
            on_start(started_id)

        try:
            return limit_commands._run(
                [sys.executable, "-c", _SLEEPER, str(pid_file)], timeout_s=30.0,
                env=dict(os.environ), cwd=tmp_path, on_start=named)
        finally:
            on_done()

    stopped = threading.Event()

    def interrupt_once_it_runs():
        # The command runs once it has written its grandchild's pid.
        deadline = time.monotonic() + 10
        while not pid_file.exists() and time.monotonic() < deadline:
            if stopped.wait(0.02):
                return
        os.kill(os.getpid(), signal.SIGINT)

    interrupter = threading.Thread(target=interrupt_once_it_runs)
    interrupter.start()
    try:
        with pytest.raises(KeyboardInterrupt):
            limit_commands.run_due([job])
    finally:
        stopped.set()
        interrupter.join()
        signal.signal(signal.SIGINT, previous)
    grand_pid = int(pid_file.read_text(encoding="utf-8"))
    try:
        # The command's own process is ended; what it started is not.
        deadline = time.time() + 5
        while time.time() < deadline:
            try:
                os.kill(started["id"].pid, 0)
            except OSError:
                break
            time.sleep(0.05)
        else:
            pytest.fail("the interrupted command kept running")
        os.kill(grand_pid, 0)
    finally:
        try:
            os.kill(grand_pid, getattr(signal, "SIGKILL", signal.SIGTERM))
        except OSError:
            pass


def test_an_interrupt_raised_while_a_command_runs_ends_only_it(tmp_path):
    pid_file = tmp_path / "grandchild.pid"
    started = {}

    def job(on_start, on_done):
        def interrupt(started_id):
            started["id"] = started_id
            on_start(started_id)
            deadline = time.time() + 10
            while not pid_file.exists() and time.time() < deadline:
                time.sleep(0.02)
            raise KeyboardInterrupt

        try:
            return limit_commands._run(
                [sys.executable, "-c", _SLEEPER, str(pid_file)], timeout_s=30.0,
                env=dict(os.environ), cwd=tmp_path, on_start=interrupt)
        finally:
            on_done()

    with pytest.raises(KeyboardInterrupt):
        limit_commands.run_due([job])
    grand_pid = int(pid_file.read_text(encoding="utf-8"))
    grand = limit_commands.proc.identity(grand_pid)
    try:
        deadline = time.time() + 5
        while time.time() < deadline and limit_commands.proc.alive(started["id"]):
            time.sleep(0.05)
        assert not limit_commands.proc.alive(started["id"])
        assert grand is not None and limit_commands.proc.alive(grand)
    finally:
        if grand is not None:
            limit_commands._end_one_process(grand)
