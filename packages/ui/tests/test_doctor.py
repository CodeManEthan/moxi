"""The ui module's doctor rows: the shell row as the lock, the units and the port give it,
and a row per page server from the shell's `/servers` data or, with the shell down, from
`servers.json`. A doctor run never connects to a port only a socket holds."""

from __future__ import annotations

import json
import os
import socket
import threading
import time
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from moxi import files, modules
from moxi.doctor import Row
from moxi.paths import Layout
from moxi_ui.loopback.api import read_runtime

from moxi_ui import doctor, health
from moxi_ui.starter import SERVERS_FILE, SERVERS_FORMAT
from test_snapshot import site  # noqa: F401 - the fixture

NOW = 1_800_000_000.0


def _stamp(seconds_ago):
    return datetime.fromtimestamp(NOW - seconds_ago, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _server(module, state="running", **extra):
    row = {"module": module, "state": state, "pid": 100 if state == "running" else None,
           "uptime_s": 30.0, "log": "/logs/shell.log", "starts": 1, "failed_starts": 0,
           "failed_in_row": 0, "crashes": 0, "last_exit": None, "last_exit_at": None,
           "last_crash_at": None, "reason": None,
           "sample": {"pid": 100, "rss": 40 * 1024**2, "cpu_s": 0.2, "fds": 10}
           if state == "running" else None,
           "open": {"requests": 0, "streams": 1} if state == "running" else None,
           "budget": {"rss": "120M", "fds": 64}}
    row.update(extra)
    return row


def _running(servers, port=8460):
    shell = {"pid": 1, "port": port, "uptime_s": 60.0, "localhost": True,
             "sample": {"pid": 1, "rss": 30 * 1024**2, "cpu_s": 1.0, "fds": 20},
             "budget": {"rss": "80M", "fds": 64}}
    return health.Probe("running", servers={"shell": shell, "servers": servers}, port=port)


def _states(rows):
    return {row.name: row.state for row in rows}


@pytest.fixture
def runtime():
    return Layout("ui").runtime_dir(create=True)


def _set_port(port):
    path = Layout("ui").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    before = path.stat().st_mtime_ns if path.exists() else None
    path.write_text(f"port = {port}\n")
    # The core reads the file again when its size or time moves. Windows' clock moves in
    # steps of about 15 ms, so a rewrite of the same size could keep its time.
    if before is not None and path.stat().st_mtime_ns <= before:
        os.utime(path, ns=(before + 1_000_000, before + 1_000_000))


# --- the rows from recorded data ----------------------------------------------------------


@pytest.mark.parametrize(("clock", "crashed"), [
    ("12-hour", "2027-01-15 1:20 PM"),
    ("24-hour", "2027-01-15 13:20"),
])
def test_the_rows_with_the_shell_up_come_from_its_servers_data(clock, crashed):
    from moxi_dev.testing import assert_no_raw_times, time_settings

    time_settings("Asia/Kolkata", clock)
    found = _running([
        _server("fine"),
        _server("heavy", sample={"pid": 101, "rss": 200 * 1024**2, "cpu_s": 0.1, "fds": 9}),
        _server("broken", state="failed", failed_in_row=3, reason="exited 3 at start"),
        _server("crashy", crashes=1, last_crash_at=_stamp(600), reason="the page server exited 1"),
        _server("old", state="idle", crashes=1, last_crash_at=_stamp(7200)),
    ])
    rows = doctor.shell_rows(found) + doctor.page_rows(found, now=NOW)
    assert all(isinstance(row, Row) and row.module == "ui" for row in rows)
    assert _states(rows) == {"shell": "ok", "page:broken": "fail", "page:crashy": "warn",
                             "page:fine": "ok", "page:heavy": "warn", "page:old": "off"}
    by = {row.name: row for row in rows}
    assert "/logs/shell.log" in by["page:broken"].detail and "exited 3" in by["page:broken"].detail
    assert "RSS 200 MB over its 120M" in by["page:heavy"].detail
    assert f"crashed at {crashed}" in by["page:crashy"].detail
    for name, problem in (
        ("broken", "The page server has failed to start several times in a row"),
        ("crashy", "The page server crashed recently"),
        ("heavy", "The page server is using more resources than its limit"),
    ):
        row = by[f"page:{name}"]
        assert (row.problem, row.fix_command) == (problem, None)
        assert row.fix_words == "Read the page server's log at /logs/shell.log"
    assert_no_raw_times(by["page:crashy"].detail, clock)
    assert "1 streams" in by["page:fine"].detail


def test_a_windows_sample_shows_open_handles_and_no_fds_warn():
    handles = {"pid": 1, "rss": 30 * 1024**2, "cpu_s": 1.0, "handles": 232}
    found = _running([_server("busy", sample={**handles, "pid": 100})])
    found.servers["shell"]["sample"] = handles
    shell = doctor.shell_rows(found)[0]
    page = doctor.page_row(found.servers["servers"][0], now=NOW)
    for row in (shell, page):
        assert row.state == "ok" and "232 open handles" in row.detail, row.detail
        assert "fds" not in row.detail
    assert "RSS 30 MB, 232 open handles, CPU 1.0 s" in shell.detail


def test_a_posix_sample_shows_fds_and_warns_over_the_budget():
    found = _running([_server("busy", sample={"pid": 100, "rss": 40 * 1024**2,
                                              "cpu_s": 0.2, "fds": 65})])
    found.servers["shell"]["sample"]["fds"] = 232
    shell = doctor.shell_rows(found)[0]
    page = doctor.page_row(found.servers["servers"][0], now=NOW)
    assert shell.state == "warn" and "RSS 30 MB, 232 fds, CPU 1.0 s" in shell.detail
    assert "232 open fds over its 64" in shell.detail
    assert (shell.problem, shell.fix_command) == (
        "The browser shell is using more resources than its limit", None)
    assert page.state == "warn" and "RSS 40 MB, 65 fds, CPU 0.2 s" in page.detail
    assert "65 open fds over its 64" in page.detail
    assert (page.problem, page.fix_command) == (
        "The page server is using more resources than its limit", None)


@pytest.mark.parametrize(("fds", "problem"), [
    (20, "The browser shell refuses localhost"),
    (65, "The browser shell is over its resource limit and refuses localhost"),
])
def test_the_health_check_and_doctor_share_the_running_shell_warning(monkeypatch, fds, problem):
    found = _running([])
    found.servers["shell"]["sample"]["fds"] = fds
    found.servers["shell"]["localhost"] = False
    monkeypatch.setattr(health, "probe", lambda *, wait: found)
    monkeypatch.setattr(doctor, "_setting_port", lambda: 8460)
    row = health.check()
    assert doctor.shell_rows(found) == [row]
    assert (row.state, row.problem, row.fix_words, row.fix_command) == (
        "warn", problem, "Open the pages at 127.0.0.1", None)


def test_a_page_can_crash_and_exceed_its_budget_without_a_log_path():
    data = _server("busy", log=None, last_crash_at=_stamp(10))
    data["sample"]["fds"] = 65
    row = doctor.page_row(data, now=NOW)
    assert (row.problem, row.fix_words, row.fix_command) == (
        "The page server crashed recently and now exceeds its resource limits", None, None)
    row = doctor.page_row({**data, "failed_in_row": 3}, now=NOW)
    assert (row.problem, row.fix_words, row.fix_command) == (
        "The page server has failed to start several times in a row", None, None)


@pytest.mark.parametrize("in_row", [1, 2])
def test_one_or_two_failed_starts_are_no_warn(in_row):
    idle = doctor.page_row(_server("flaky", state="idle", failed_in_row=in_row,
                                   failed_starts=in_row, reason="exited 3 at start"), now=NOW)
    assert idle.state == "off" and idle.detail.startswith("not running (idle); 1 starts")
    running = doctor.page_row(_server("flaky", failed_in_row=in_row, reason="exited 3"),
                              now=NOW)
    assert running.state == "ok" and "exited 3" not in running.detail


def test_a_shell_listening_off_its_port_setting_is_a_warn(runtime):
    _set_port(8471)
    row = doctor.shell_rows(_running([], port=8460))[0]
    assert row.state == "warn" and "8471" in row.detail and row.fix
    assert (row.problem, row.fix_command) == (
        "The browser shell is listening on a different port than configured", None)
    assert "moxi ui stop" in row.fix_words and "moxi ui open" in row.fix_words
    _set_port(8460)
    assert doctor.shell_rows(_running([], port=8460))[0].state == "ok"


@pytest.mark.parametrize(("clock", "last_exit"), [
    ("12-hour", "2027-01-15 1:29 PM"),
    ("24-hour", "2027-01-15 13:29"),
])
def test_with_the_shell_down_the_page_rows_come_from_servers_json(runtime, clock, last_exit):
    from moxi_dev.testing import assert_no_raw_times, time_settings

    time_settings("Asia/Kolkata", clock)
    path = Layout("ui").state_dir() / SERVERS_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"format": SERVERS_FORMAT, "modules": {
        "broken": {"starts": 0, "failed_starts": 4, "failed_in_row": 4, "reason": "exit 3"},
        "crashy": {"starts": 2, "crashes": 1, "last_exit": 1, "last_exit_at": _stamp(60),
                   "last_crash_at": _stamp(60)},
        "calm": {"starts": 5, "last_exit": 0, "last_exit_at": _stamp(60)},
    }}))
    rows = doctor.page_rows(health.Probe("down"), now=NOW)
    assert _states(rows) == {"page:broken": "fail", "page:calm": "off", "page:crashy": "warn"}
    by = {row.name: row for row in rows}
    assert "shell.log" in by["page:broken"].detail
    assert (by["page:broken"].problem, by["page:broken"].fix_command) == (
        "The page server has failed to start several times in a row", None)
    assert (by["page:crashy"].problem, by["page:crashy"].fix_command) == (
        "The page server crashed recently", None)
    assert f"last exit 0 at {last_exit}" in by["page:calm"].detail
    assert_no_raw_times("\n".join(row.detail or "" for row in rows), clock)
    # A missing file is no rows.
    path.unlink()
    assert doctor.page_rows(health.Probe("down"), now=NOW) == []


@pytest.mark.parametrize("task, state, problem, command", [
    (None, "warn", "No Windows logon task is available to start the browser shell", "moxi install ui"),
    (SimpleNamespace(state="missing", enabled=None, last=None), "warn",
     "No Windows logon task is available to start the browser shell", "moxi install ui"),
    (SimpleNamespace(state="inactive", enabled=False, last=None), "warn",
     "The Windows logon task that starts the browser shell is disabled", "moxi install ui"),
    (SimpleNamespace(state="failed", enabled=True, last={"exit": 1}), "warn",
     "The browser shell's last run ended with an error", "moxi ui open"),
    (SimpleNamespace(state="unknown", enabled=None, last=None, detail="schtasks timed out"),
     "warn", "Moxi could not read the browser shell's Windows logon task", None),
    (SimpleNamespace(state="inactive", enabled=True, last=None), "off", None, None),
])
def test_on_windows_the_task_row_stands_beside_a_held_port(monkeypatch, task, state,
                                                        problem, command):
    monkeypatch.setattr(health, "_platform", lambda: "win32")
    held = doctor.shell_rows(health.Probe("held", task=task, port=8460,
                                          detail="port 8460 is held by another program"))
    assert [(row.name, row.state) for row in held] == [("shell", "fail"), ("logon task", state)]
    assert (held[0].problem, held[0].fix_command) == (
        "Another program is using the browser shell's port", None)
    assert (held[1].problem, held[1].fix_command) == (problem, command)
    if task is not None and task.state == "failed":
        assert "exited with 1" in held[1].detail and "within a minute" in held[1].detail
    if task is not None and task.state == "unknown":
        assert "could not be read: schtasks timed out" in held[1].detail
    # With the port free, the task's state is the shell row itself.
    down = doctor.shell_rows(health.Probe("down", task=task, port=8460))
    assert [(row.name, row.state) for row in down] == [("shell", state)]
    assert down[0] == held[1]._replace(name="shell")


def test_an_unreadable_port_setting_leaves_the_logon_task_visible(monkeypatch):
    monkeypatch.setattr(health, "_platform", lambda: "win32")
    rows = doctor.shell_rows(health.Probe("error", detail="the port can't be read: bad setting"))
    assert [(row.name, row.state, row.problem, row.fix_command) for row in rows] == [
        ("shell", "fail", "Moxi could not get a valid port from the browser shell's settings", None),
        ("logon task", "warn", "No Windows logon task is available to start the browser shell",
         "moxi install ui"),
    ]


def test_an_out_of_range_port_leaves_the_value_in_the_shell_detail(monkeypatch):
    monkeypatch.setattr(health.cli, "lock_held", lambda: False)
    monkeypatch.setattr(health, "_units_status", lambda: [])
    _set_port(70000)

    found = health.probe()
    row = health.shell_row(found)
    assert found.state == "error" and row.state == "fail"
    assert "70000" in row.detail
    assert (row.problem, row.fix_command) == (
        "Moxi could not get a valid port from the browser shell's settings", None)


def test_a_held_port_from_a_failed_shell_proof_has_no_logon_task_read(monkeypatch):
    monkeypatch.setattr(health, "_platform", lambda: "win32")
    found = health.Probe("held", info=SimpleNamespace(port=8460), port=8460)
    shell, task = doctor.shell_rows(found)
    assert (shell.problem, shell.fix_command) == (
        "Moxi could not verify that its browser shell answered on the port", None)
    assert (task.name, task.state, task.problem, task.fix_command) == (
        "logon task", "warn",
        "Moxi could not verify the browser shell and did not check its Windows logon task", None)
    assert task.fix == "Check the browser shell's logon task in Windows Task Scheduler"


# --- the probe the rows rest on -----------------------------------------------------------


class Listener:
    """A listener on a free port that counts the connections made to it."""

    def __init__(self):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.sock.setblocking(False)  # noqa: FBT003 -- socket API requires a positional bool
        self.port = self.sock.getsockname()[1]

    def connects(self):
        count = 0
        while True:
            try:
                conn, _ = self.sock.accept()
            except BlockingIOError:
                return count
            conn.close()
            count += 1

    def close(self):
        self.sock.close()


@pytest.fixture
def listener(runtime):
    held = Listener()
    _set_port(held.port)
    yield held
    held.close()


V4, V6 = "moxi-ui-shell.socket", "moxi-ui-shell-1.socket"


def _socket_unit(state="active", detail="listening", backend="systemd"):
    """The socket state as the core's `units.status` gives it."""
    from moxi.units import UnitState

    epoch = f"{V4}=a1,{V6}=b2" if state == "active" and backend == "systemd" else None
    return UnitState("ui", "shell", "socket", backend, state, detail=detail, epoch=epoch)


def test_idle_under_an_active_socket_the_doctor_makes_no_connect(monkeypatch, listener):
    monkeypatch.setattr(health, "_units_status", lambda: [_socket_unit()])
    rows = list(doctor.rows())
    assert rows[0].name == "shell" and rows[0].state == "off" and "socket" in rows[0].detail
    assert listener.connects() == 0


@pytest.mark.parametrize(("state", "detail", "row"), [
    pytest.param("failed", f"failed: {V6}", "warn", id="v6 failed"),
    pytest.param("inactive", f"not active: {V6}", "warn", id="v6 inactive"),
    pytest.param("failed", f"failed: {V4}", "fail", id="v4 failed"),
    pytest.param("inactive", f"not active: {V4}, {V6}", "fail", id="both inactive"),
    # The core names an inactive and a missing unit alike, after the failed one.
    pytest.param("failed", f"failed: {V6}; not active: {V4}", "fail",
                 id="v4 inactive, v6 failed"),
    pytest.param("failed", f"failed: {V6}; not active: {V4}", "fail",
                 id="v4 missing, v6 failed"),
])
def test_a_socket_not_all_listening_makes_no_connect(monkeypatch, listener, state, detail,
                                                      row):
    """[::1] alone not held: the shell still starts on 127.0.0.1 and refuses localhost, a
    warn; 127.0.0.1 not held is the fail row, naming the unit."""
    from moxi import units

    monkeypatch.setattr(units, "ids", lambda module, name, kind="daemon": (V4, V6))
    monkeypatch.setattr(health, "_units_status", lambda: [_socket_unit(state, detail)])
    found = health.probe(wait=0)
    assert found.state == ("partial" if row == "warn" else "socket")
    health_row = health.shell_row(found)
    found = next(doctor.rows())
    assert found.name == "shell" and found.state == row
    assert found == health_row
    assert detail in found.detail and found.fix_command == "moxi install ui"
    if row == "warn":
        assert "localhost is refused" in found.detail
        assert found.problem == "The browser socket listens only on IPv4, so the shell refuses localhost"
    else:
        assert found.problem == "The browser socket is not listening as expected"
    assert listener.connects() == 0


def test_with_no_socket_the_doctor_connects_once_and_a_listener_is_another_program(
        monkeypatch, listener):
    monkeypatch.setattr(health, "_units_status", lambda: [])
    row = next(doctor.rows())
    assert row.state == "fail" and "another program" in row.detail
    assert (row.problem, row.fix_command) == ("Another program is using the browser shell's port", None)
    assert listener.connects() == 1
    # systemd's row: on Windows an unknown task read goes on to the connect (no socket).
    monkeypatch.setattr(health, "_platform", lambda: "linux")
    monkeypatch.setattr(health, "_units_status", lambda: [
        SimpleNamespace(module="ui", name="shell", kind="daemon", state="unknown",
                        detail="read failed", backend="systemd")])
    row = next(doctor.rows())
    assert row.state == "warn" and listener.connects() == 0
    assert (row.problem, row.fix_command) == (
        "Moxi could not read the service status for the browser shell", None)


@pytest.mark.parametrize("state", ["failed", "unknown"])
def test_on_windows_every_task_state_goes_on_to_the_connect(monkeypatch, listener, state):
    monkeypatch.setattr(health, "_platform", lambda: "win32")
    task = SimpleNamespace(module="ui", name="shell", kind="daemon", backend="schtasks",
                           state=state, enabled=True, last={"exit": 1}, detail="")
    # The core gives the skipped socket as `off` beside the task: no socket holds the port.
    off = _socket_unit("off", "the socket is skipped on Windows; the daemon binds its own",
                       backend="schtasks")
    monkeypatch.setattr(health, "_units_status", lambda: [task, off])
    rows = list(doctor.rows())
    assert [(r.name, r.state) for r in rows[:2]] == [("shell", "fail"), ("logon task", "warn")]
    assert (rows[0].problem, rows[0].fix_command) == (
        "Another program is using the browser shell's port", None)
    assert (rows[1].problem, rows[1].fix_command) == (
        ("The browser shell's last run ended with an error", "moxi ui open") if state == "failed"
        else ("Moxi could not read the browser shell's Windows logon task", None))
    assert listener.connects() == 1


@pytest.mark.parametrize("units", ["socket", "listening"])
def test_a_held_lock_with_no_file_is_starting_never_idle_or_another_program(
        monkeypatch, listener, units):
    monkeypatch.setattr(health, "WAIT", 0.4)
    monkeypatch.setattr(health, "_units_status",
                        lambda: [_socket_unit()] if units == "socket" else [])
    with files.lock(Layout("ui").runtime_dir() / "page.lock", timeout_s=0):
        row = next(doctor.rows())
    assert row.state == "warn" and "starting or stopping" in row.detail
    assert (row.problem, row.fix_command) == (
        "The browser shell did not answer and may still be starting or stopping", None)
    assert listener.connects() == 0


def test_a_failed_proof_then_no_file_is_this_users_shell_stopping(monkeypatch):
    """A 503 from this user's own shell at its connection cap fails the proof; when the
    shell then removes its file, the last round read no file, so it is not another
    program."""
    from moxi_ui.loopback.api import NotOurServer

    info = SimpleNamespace(port=8460, server_id="a")
    files_read = [info]
    monkeypatch.setattr(health, "read_runtime",
                        lambda module: files_read.pop(0) if files_read else None)

    def refused(found, timeout):
        raise NotOurServer("503")

    monkeypatch.setattr(health, "_servers", refused)
    monkeypatch.setattr(health, "POLL", 0.01)
    found = health._held(0.1)
    assert found.state == "starting"
    assert (health.shell_row(found).problem, health.shell_row(found).fix_command) == (
        "The browser shell did not answer and may still be starting or stopping", None)
    # A proof that fails to the end is another program.
    monkeypatch.setattr(health, "read_runtime", lambda module: info)
    found = health._held(0.1)
    assert found.state == "held"
    row = health.shell_row(found)
    assert (row.problem, row.fix_command) == (
        "Moxi could not verify that its browser shell answered on the port", None)


def test_a_runtime_file_that_appears_within_the_wait_gives_the_running_row(monkeypatch, site):
    from moxi_ui.snapshot import ModuleSnapshot
    from test_snapshot import _serve

    monkeypatch.setattr(health, "_units_status", lambda: [_socket_unit()])
    started = []

    def late():
        time.sleep(0.5)
        started.append(_serve(snapshot=ModuleSnapshot(cwd=Layout("ui").runtime_dir(),
                                                      dirs=[str(site)])))

    with files.lock(Layout("ui").runtime_dir() / "page.lock", timeout_s=0):
        assert read_runtime("ui") is None
        thread = threading.Thread(target=late)
        thread.start()
        try:
            rows = list(doctor.rows())
        finally:
            thread.join(15)
            for shell, serving in started:
                shell.stop()
                serving.join(15)
                shell.close()
    assert rows[0].name == "shell" and rows[0].state in ("ok", "warn")
    assert rows[0].detail.startswith("running: pid")


# --- the announcement ----------------------------------------------------------------------


def test_the_core_runs_the_modules_doctor(runtime):
    from moxi import proc
    from moxi.paths import python

    found = modules.load("ui")
    assert found.doctor == "moxi_ui.doctor:rows" and not found.budgets
    done = proc.run([str(python()), "-P", "-m", "moxi", "doctor", "ui", "--json"],
                    timeout_s=60, cwd=str(runtime))
    rows = [row for row in json.loads(done.stdout) if row["module"] == "ui"]
    names = [row["name"] for row in rows]
    assert "shell" in names and "DOCTOR" not in names
