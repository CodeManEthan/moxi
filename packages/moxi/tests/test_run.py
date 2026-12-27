"""The gate, `moxi run`: its strict argument list, the switch read against `moxi.config`
in every state, its exit codes and run lines, `--log`, `--restart`, `--runtime`, the two
wrap forms, which unit's run a process is in, and the core's stores in a module's state
directory."""

from __future__ import annotations

import json
import os
import signal
import stat
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from moxi import cli, config, files, paths, run, units
from moxi.config import ConfigError, Schema

SCHEMA = """
[snapshot.enabled]
type = "bool"
default = false
doc = "Take a snapshot every five minutes."
read = "use"

[rows]
type = "table"
items = "bool"
default = {}
doc = "A switch per row."
read = "use"
"""

POSIX = pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
#: The gate as its own process, as a unit runs it.
GATE = [sys.executable, "-c", "import sys; from moxi.run import main; sys.exit(main())"]
PY = sys.executable
#: The interpreter itself, for a child that needs only the standard library and whose own
#: pid a test compares with the one the gate records: on Windows a venv's python.exe starts
#: the interpreter as its child, so a child run by `PY` reports a pid the gate never started.
BASE_PY = getattr(sys, "_base_executable", None) or sys.executable


@pytest.fixture
def demo(site, tmp_path, monkeypatch):
    """Module `demo` with SCHEMA, its roots in the test's tmp. Returns its config file."""
    site.write("moxi_demo/settings.toml", SCHEMA)
    site.module("demo", SETTINGS="'settings.toml'")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("MOXI_HOME", str(tmp_path / "moxi-home"))
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    for name in ("CONFIG_HOME", "STATE_HOME", "HOME", "RUNTIME_DIR"):
        monkeypatch.delenv(f"MOXI_DEMO_{name}", raising=False)
    for name in ("SERVICE_RESULT", "EXIT_CODE", "EXIT_STATUS", "INVOCATION_ID",
                 "MOXI_RUN_UNIT"):
        monkeypatch.delenv(name, raising=False)
    path = paths.Layout("demo").config_file()
    assert str(path).startswith(str(tmp_path))
    return path


def write_config(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def lines(module: str = "demo") -> list[dict]:
    return files.read_records(run.runs_path(module))


def gate(*args: str, env: dict | None = None, timeout: float = 60) -> subprocess.CompletedProcess:
    return subprocess.run([*GATE, *args], capture_output=True, text=True, timeout=timeout,
                          env=env)


def py(code: str) -> list[str]:
    return [PY, "-c", textwrap.dedent(code)]


# -- the argument list -------------------------------------------------------------------

@pytest.mark.parametrize("argv", [
    [],
    ["--record", "demo/snapshot"],                                     # no command
    ["--record", "demo/snapshot", "--"],                               # an empty one
    ["--if", "demo.snapshot.enabled", "--", PY],                       # no --record
    ["--record", "demo", "--", PY],
    ["--record", "Demo/snapshot", "--", PY],
    ["--record", "demo/Snap_shot", "--", PY],
    ["--record", "demo/snapshot", "--if", "demo", "--", PY],
    ["--record", "demo/snapshot", "--if", "demo.", "--", PY],
    ["--record", "demo/snapshot", "--if", "demo.a..b", "--", PY],
    ["--record", "demo/snapshot", "--if", "other.snapshot.enabled", "--", PY],
    ["--record", "demo/snapshot", "--record", "demo/snapshot", "--", PY],
    ["--record", "demo/snapshot", "--iff", "demo.x", "--", PY],
    ["--record", "demo/snapshot", "--if=demo.x", "--", PY],
    ["--record", "demo/snapshot", "--log", "relative.log", "--", PY],
    ["--record", "demo/snapshot", "--stop", "tree", "--", PY],
    ["--record", "demo/snapshot", "--if", "--", PY],
    ["--record", "demo/snapshot", PY],                                  # no --
    ["--home", "relative", "--record", "demo/snapshot", "--", PY],
    ["--home", "--record", "demo/snapshot", "--", PY],
])
def test_a_bad_argument_list_exits_2_and_runs_nothing(demo, tmp_path, argv, capsys):
    marker = tmp_path / "ran"
    if argv and argv[-1] == PY:
        argv = [*argv, "-c", f"open({str(marker)!r}, 'w')"]
    assert run.main(argv) == 2
    assert not marker.exists()
    assert lines() == []
    assert "usage: moxi run" in capsys.readouterr().err


@pytest.mark.parametrize("argv", [
    ["--record", "demo/backup", "--condition"],                         # no --if
    ["--if", "demo.rows.backup", "--record", "demo/backup", "--condition", "--restart"],
    ["--if", "demo.rows.backup", "--record", "demo/backup", "--condition", "--result"],
    ["--if", "demo.rows.backup", "--record", "demo/backup", "--condition", "--", PY],
    ["--if", "demo.rows.backup", "--record", "demo/bad name", "--condition"],
])
def test_a_bad_condition_argument_list_exits_255_with_no_run_line(demo, argv):
    assert run.main(argv) == 255
    assert lines() == []


@pytest.mark.parametrize("argv", [
    ["--if", "demo.rows.backup", "--record", "demo/backup", "--result"],
    ["--record", "demo/backup", "--result", "--log", "/tmp/x"],
    ["--record", "demo/backup", "--result", "--", PY],
    ["--record", "demo", "--result"],
])
def test_a_bad_result_argument_list_still_exits_0(demo, argv):
    assert run.main(argv) == 0
    assert lines() == []


def test_the_forms_parse():
    args = run.parse(["--if", "demo.rows.backup", "--record", "demo/backup", "--condition"])
    assert (args.condition, args.switch, args.unit) == (True, ("demo", "rows.backup"),
                                                        "demo/backup")
    args = run.parse(["--record", "demo/backup", "--result"])
    assert (args.result, args.switch) == (True, None)
    args = run.parse(["--record", "comms/daemon", "--log", str(Path("/x/daemon.log").absolute()),
                      "--restart", "--runtime", "--stop", "process", "--", "a", "--b"])
    assert (args.restart, args.runtime, args.stop, args.argv) == (True, True, "process",
                                                                  ("a", "--b"))
    assert run.parse(["--record", "a/b", "--", "c"]).stop == "group"


def test_home_parses_in_every_form():
    home = str(Path("/homes/b").absolute())
    assert run.parse(["--home", home, "--record", "a/b", "--", "c"]).home == home
    assert run.parse(["--home", home, "--if", "demo.rows.backup", "--record",
                      "demo/backup", "--condition"]).home == home
    assert run.parse(["--home", home, "--record", "demo/backup", "--result"]).home == home
    assert run.parse(["--record", "a/b", "--", "c"]).home is None


def test_home_is_the_home_the_switch_the_run_line_and_the_command_follow(demo, tmp_path,
                                                                        monkeypatch):
    """A task has no environment of its own, so the gate is told the home it was written
    from: it reads the switch and writes the run line there, and the command runs with it,
    whatever `MOXI_HOME` the gate was started with."""
    other = tmp_path / "other-home"
    monkeypatch.setenv("MOXI_HOME", str(other))
    write_config(paths.Layout("demo").config_file(), "[snapshot]\nenabled = true\n")
    other_runs = run.runs_path("demo")
    monkeypatch.setenv("MOXI_HOME", str(tmp_path / "moxi-home"))
    seen = tmp_path / "seen"
    done = gate("--home", str(other), "--if", "demo.snapshot.enabled", "--record",
                "demo/snapshot", "--", *py(f"""
                import os
                open({str(seen)!r}, "w").write(os.environ["MOXI_HOME"])
                """))
    assert done.returncode == 0, done.stderr
    assert seen.read_text() == str(other)
    assert [r["result"] for r in files.read_records(other_runs)] == ["ran"]
    assert lines() == []


def test_help_runs_nothing(capsys):
    assert run.main(["--help"]) == 0
    assert "usage: moxi run" in capsys.readouterr().out


def test_moxi_run_is_the_gate(demo, capsys):
    assert cli.main(["run", "--record", "demo/snapshot", "--", PY, "-c", "pass"]) == 0
    assert [r["result"] for r in lines()] == ["ran"]
    assert cli.main(["run"]) == 2


def test_the_command_starts_with_a_copy_of_the_gate_s_env(demo, monkeypatch):
    seen = []
    real = subprocess.Popen

    def popen(argv, *args, **options):
        seen.append(options.get("env"))
        return real(argv, *args, **options)

    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setenv("MOXI_GATE_NOTE", "from-the-gate")
    assert run.main(["--record", "demo/snapshot", "--", PY, "-c", "pass"]) == 0
    mark = seen[0].pop("MOXI_RUN_UNIT")
    assert seen[0] == dict(os.environ) and seen[0] is not os.environ
    assert mark.startswith(f"demo/snapshot {os.getpid()} ")


@pytest.mark.skipif(sys.platform != "win32", reason="the variable is put on Windows only")
def test_the_gate_s_command_doesn_t_hold_what_the_gate_put_for_itself(demo):
    holds = ("import os, sys; sys.exit(3 if 'NoDefaultCurrentDirectoryInExePath' in "
             "os.environ else 0)")
    env = {name: value for name, value in os.environ.items()
           if name.upper() != "NODEFAULTCURRENTDIRECTORYINEXEPATH"}
    done = subprocess.run([PY, "-P", "-m", "moxi", "run", "--record", "demo/snapshot", "--",
                           PY, "-I", "-c", holds], capture_output=True, text=True,
                          timeout=60, env=env)
    assert done.returncode == 0, done.stderr
    assert [r["exit"] for r in lines()] == [0]


# -- the switch, against moxi.config in every state --------------------------------------

def settings():
    return config.load("demo", Schema.parse(SCHEMA))


def both(key: str):
    """The gate's read and moxi.config's of switch `key`; config's is "fail" on a failed
    check."""
    on, _why = run.read_switch("demo", key)
    try:
        value = settings()[key]
    except ConfigError:
        value = "fail"
    return on, value


@pytest.mark.parametrize("key", ["snapshot.enabled", "rows.backup"])
def test_the_gate_and_moxi_config_agree_in_every_state(demo, key):
    assert both(key) == (False, False)                          # no file
    write_config(demo, "")
    assert both(key) == (False, False)                          # no key, no table
    if key == "rows.backup":
        write_config(demo, "[rows]\nother = true\n")
        assert both(key) == (False, False)                      # no entry
    config.set_value("demo", key, "yes", by="cli")
    assert both(key) == (True, True)
    config.set_value("demo", key, "no", by="cli")
    assert both(key) == (False, False)
    config.unset("demo", key, by="cli")
    assert both(key) == (False, False)                          # unset


@pytest.mark.parametrize("text,key", [
    ('[snapshot]\nenabled = "yes"\n', "snapshot.enabled"),
    ("snapshot = 3\n", "snapshot.enabled"),
    ('[rows]\nbackup = "yes"\n', "rows.backup"),
    ("rows = 3\n", "rows.backup"),
])
def test_a_hand_written_bad_value_is_unreadable_at_the_gate_and_fails_in_config(
        demo, text, key):
    write_config(demo, text)
    assert both(key) == (None, "fail")


def test_a_file_that_wont_parse_is_unreadable(demo):
    write_config(demo, "[snapshot\n")
    on, why = run.read_switch("demo", "snapshot.enabled")
    assert on is None and "not valid TOML" in why


# -- the first form ----------------------------------------------------------------------

def test_off_writes_one_off_line_and_runs_nothing(demo, tmp_path):
    marker = tmp_path / "ran"
    code = run.main(["--if", "demo.snapshot.enabled", "--record", "demo/snapshot", "--",
                     PY, "-c", f"open({str(marker)!r}, 'w')"])
    assert code == 0 and not marker.exists()
    [line] = lines()
    assert line["unit"] == "demo/snapshot" and line["result"] == "off"
    assert line["exit"] == 0 and set(line) == {"unit", "at", "seconds", "result", "exit"}


def test_unreadable_exits_3_with_one_line(demo, capsys):
    write_config(demo, "[snapshot]\nenabled = 1\n")
    code = run.main(["--if", "demo.snapshot.enabled", "--record", "demo/snapshot", "--",
                     PY, "-c", "pass"])
    assert code == 3
    assert [(r["result"], r["exit"]) for r in lines()] == [("unreadable", 3)]
    assert "not true or false" in capsys.readouterr().err


def test_on_runs_the_command_and_exits_with_its_code(demo):
    config.set_value("demo", "snapshot.enabled", value=True, by="cli")
    code = run.main(["--if", "demo.snapshot.enabled", "--record", "demo/snapshot", "--",
                     *py("import time, sys; time.sleep(0.2); sys.exit(4)")])
    assert code == 4
    [line] = lines()
    assert (line["result"], line["exit"]) == ("ran", 4)
    assert line["seconds"] >= 0.2
    assert line["at"].endswith("Z") and len(line["at"]) == 20


def test_without_if_the_command_just_runs(demo):
    assert run.main(["--record", "demo/user-row", "--", PY, "-c", "pass"]) == 0
    assert [(r["unit"], r["result"]) for r in lines()] == [("demo/user-row", "ran")]


def test_a_runtime_run_line_keeps_its_precise_start_alongside_the_stamp(demo):
    args = run.parse(["--record", "demo/daemon", "--runtime", "--", PY])
    run._line(args, at=1_767_225_600.875, seconds=0.125, result="ran", code=3)
    [line] = lines()
    assert line == {"unit": "demo/daemon", "at": "2026-01-01T00:00:00Z",
                    "started": 1_767_225_600.875, "seconds": 0.125, "result": "ran", "exit": 3}


def test_a_command_that_cannot_start_is_127(demo, tmp_path):
    code = run.main(["--record", "demo/snapshot", "--", str(tmp_path / "missing")])
    assert code == 127
    assert [(r["result"], r["exit"]) for r in lines()] == [("not-started", 127)]


def test_the_command_has_the_gates_stdio(demo):
    done = gate("--record", "demo/snapshot", "--",
                *py("import sys; print('out'); print('err', file=sys.stderr)"))
    assert done.returncode == 0
    assert done.stdout == "out\n" and done.stderr == "err\n"


@pytest.mark.parametrize(("ttys", "shared"), [((), False), ((1,), True), ((0, 2), True)])
def test_the_gate_shares_a_console_it_has(monkeypatch, ttys, shared):
    monkeypatch.setattr(os, "isatty", lambda fd: fd in ttys)
    assert run._has_console() is shared


@pytest.mark.skipif(sys.platform != "win32", reason="Windows creation flags")
@pytest.mark.parametrize("console", [True, False])
def test_a_command_opens_no_window_unless_the_gate_has_a_console(demo, monkeypatch,
                                                                  tmp_path, console):
    flags, real_popen, command = [], subprocess.Popen, str(tmp_path / "x.exe")

    def refused(argv, *more, **options):
        if list(argv)[:1] != [command]:   # platform's own `ver`, say
            return real_popen(argv, *more, **options)
        flags.append(options["creationflags"])
        raise OSError("not started here")

    monkeypatch.setattr(run, "_has_console", lambda: console)
    monkeypatch.setattr(subprocess, "Popen", refused)
    assert run.main(["--record", "demo/snapshot", "--", command]) == 127
    assert bool(flags[0] & subprocess.CREATE_NO_WINDOW) is not console


@POSIX
def test_a_command_ended_by_a_signal_is_128_plus_its_number(demo):
    code = run.main(["--record", "demo/snapshot", "--",
                     *py("import os, signal; os.kill(os.getpid(), signal.SIGTERM)")])
    assert code == 128 + signal.SIGTERM
    assert [(r["result"], r["exit"]) for r in lines()] == [("ran", 143)]


def test_an_unwritable_run_record_changes_no_exit(demo, capsys):
    state = run.runs_path("demo")
    state.mkdir(parents=True)                  # a directory where the record would be
    assert run.main(["--record", "demo/snapshot", "--", PY, "-c", "raise SystemExit(5)"]) == 5
    assert "cannot write the run line" in capsys.readouterr().err


@POSIX
def test_sigterm_reaches_the_command_and_the_run_is_recorded(demo, tmp_path):
    ready = tmp_path / "ready"
    child = py(f"""
        import pathlib, time
        pathlib.Path({str(ready)!r}).write_text("x")
        time.sleep(30)
        """)
    proc = subprocess.Popen([*GATE, "--record", "demo/daemon", "--", *child])
    _wait_for(ready.exists)
    proc.send_signal(signal.SIGTERM)
    assert proc.wait(timeout=20) == 143
    assert [(r["result"], r["exit"]) for r in lines()] == [("ran", 143)]


def _wait_for(check, seconds: float = 20.0) -> None:
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.02)


# -- --log -------------------------------------------------------------------------------

def test_log_takes_stdout_and_stderr(demo, tmp_path):
    log = run.log_path("demo", "daemon")
    done = gate("--record", "demo/daemon", "--log", str(log), "--",
                *py("import sys; print('out', flush=True); print('err', file=sys.stderr)"))
    assert done.returncode == 0 and done.stdout == ""
    assert sorted(log.read_text().split()) == ["err", "out"]
    assert log.parent == paths.Layout("demo").state_dir() / "logs"


def test_log_rolls_past_its_cap(demo, monkeypatch):
    monkeypatch.setattr(run, "LOG_CAP", 1000)
    log = run.log_path("demo", "daemon")
    code = run.main(["--record", "demo/daemon", "--log", str(log), "--",
                     *py("""
                         import sys
                         for i in range(30):  # bytes: a text stdout ends \\r\\n on Windows
                             sys.stdout.buffer.write(b"x" * 99 + b"\\n")
                             sys.stdout.flush()
                         """)])
    assert code == 0
    older = log.with_name("daemon.log.1")
    assert older.stat().st_size == 1000                  # rolled when it reached the cap
    assert log.stat().st_size == 1000                    # rolls on the next write


@POSIX
def test_the_logs_missing_dirs_are_each_made_0700(tmp_path):
    shared = tmp_path / "shared"
    shared.mkdir()
    os.chmod(shared, 0o775)
    log = run._Log(shared / "a" / "b" / "daemon.log")
    old = os.umask(0)
    try:
        log.write(b"x\n")
    finally:
        os.umask(old)
        log.close()
    for each in (shared / "a", shared / "a" / "b"):
        assert stat.S_IMODE(os.stat(each).st_mode) == 0o700, each
    assert stat.S_IMODE(os.stat(shared).st_mode) == 0o775


def test_a_command_that_cannot_start_says_so_in_the_log(demo, tmp_path):
    log = run.log_path("demo", "daemon")
    missing = tmp_path / "missing"
    assert run.main(["--record", "demo/daemon", "--log", str(log), "--", str(missing)]) == 127
    assert f"cannot start {missing}" in log.read_text()


# -- --runtime ---------------------------------------------------------------------------

def test_runtime_file_names_the_running_command_and_goes_with_it(demo, tmp_path):
    path = run.runtime_path("demo", "daemon")
    seen = tmp_path / "seen"
    code = run.main(["--record", "demo/daemon", "--runtime", "--", BASE_PY, "-c",
                     textwrap.dedent(f"""
                         import os, pathlib, time
                         p = pathlib.Path({str(path)!r})
                         for _ in range(200):
                             if p.exists():
                                 break
                             time.sleep(0.02)
                         pathlib.Path({str(seen)!r}).write_text(p.read_text() + " " + str(os.getpid()))
                         """)])
    assert code == 0
    text, pid = seen.read_text().rsplit(" ", 1)
    recorded = json.loads(text)
    assert recorded["pid"] == int(pid) and isinstance(recorded["started"], float)
    assert not path.exists()
    assert path.parent == paths.core().runtime_dir() / "units"


# -- --restart ---------------------------------------------------------------------------

def test_restart_writes_a_line_per_exit_before_each_wait(demo, tmp_path, monkeypatch):
    waits: list[float] = []
    monkeypatch.setattr(run._Stopper, "sleep", lambda self, s: waits.append(s) or False)
    count = tmp_path / "count"
    seen = tmp_path / "seen"
    runs = run.runs_path("demo")
    child = py(f"""
        import pathlib, sys
        c = pathlib.Path({str(count)!r}); n = int(c.read_text()) if c.exists() else 0
        c.write_text(str(n + 1))
        lines = pathlib.Path({str(runs)!r})
        with open({str(seen)!r}, "a") as fh:
            fh.write(str(len(lines.read_text().splitlines()) if lines.exists() else 0) + "\\n")
        sys.exit(0 if n == 3 else 3)
        """)
    assert run.main(["--record", "demo/daemon", "--restart", "--", *child]) == 0
    assert [(r["result"], r["exit"]) for r in lines()] == [("ran", 3)] * 3 + [("ran", 0)]
    assert seen.read_text().split() == ["0", "1", "2", "3"]   # each line before the next run
    assert waits == [2.0, 4.0, 8.0]


def test_restart_waits_double_to_60_and_start_again_after_ten_minutes_up(demo, monkeypatch):
    waits: list[float] = []
    lasted = iter([1, 1, 1, 1, 1, 1, 1, 700, 1, 1, 0])
    codes = iter([1] * 10 + [0])

    def once(args, stopper, env):
        return next(codes), next(lasted)

    monkeypatch.setattr(run, "_once", once)
    monkeypatch.setattr(run._Stopper, "sleep", lambda self, s: waits.append(s) or False)
    assert run.main(["--record", "demo/daemon", "--restart", "--", "x"]) == 0
    assert waits == [2, 4, 8, 16, 32, 60, 60, 2, 4, 8]


def test_without_restart_a_failing_command_runs_once(demo):
    assert run.main(["--record", "demo/daemon", "--", PY, "-c", "raise SystemExit(1)"]) == 1
    assert len(lines()) == 1


@POSIX
def test_a_stop_signal_ends_the_restart_loop(demo, tmp_path):
    ready = tmp_path / "ready"
    child = py(f"""
        import pathlib, time
        pathlib.Path({str(ready)!r}).write_text("x")
        time.sleep(30)
        """)
    proc = subprocess.Popen([*GATE, "--record", "demo/daemon", "--restart", "--", *child])
    _wait_for(ready.exists)
    proc.send_signal(signal.SIGTERM)
    assert proc.wait(timeout=20) == 143
    assert [(r["result"], r["exit"]) for r in lines()] == [("ran", 143)]


@POSIX
def test_a_stop_signal_during_the_wait_ends_the_gate(demo, tmp_path):
    proc = subprocess.Popen([*GATE, "--record", "demo/daemon", "--restart", "--",
                             PY, "-c", "raise SystemExit(7)"])
    _wait_for(lambda: len(lines()) >= 1)
    proc.send_signal(signal.SIGTERM)
    assert proc.wait(timeout=20) == 7
    assert [r["exit"] for r in lines()] == [7]


# -- Windows: the job ------------------------------------------------------------------

@pytest.mark.skipif(sys.platform != "win32", reason="Job Objects are Windows's")
@pytest.mark.parametrize("stop,survives", [("group", False), ("process", True)])
def test_ending_the_gate_ends_the_job_unless_a_child_broke_away(demo, tmp_path, stop,
                                                               survives):
    from moxi import proc as mproc

    pidfile = tmp_path / "grandchild"
    child = py(f"""
        import os, pathlib, sys, time
        from moxi import proc
        pid = proc.spawn([sys.executable, "-c", "import time; time.sleep(60)"],
                         detached=True)
        part = pathlib.Path({str(pidfile) + '.part'!r})
        part.write_text(str(pid))
        os.replace(part, {str(pidfile)!r})
        time.sleep(60)
        """)
    gate_proc = subprocess.Popen([*GATE, "--record", "demo/daemon", "--stop", stop, "--",
                                  *child])
    _wait_for(pidfile.exists)
    grandchild = mproc.identity(int(pidfile.read_text()))
    gate_proc.kill()
    gate_proc.wait(timeout=20)
    time.sleep(1)
    try:
        assert mproc.alive(grandchild) is survives
    finally:
        if mproc.alive(grandchild):
            os.kill(grandchild.pid, signal.SIGTERM)


@pytest.mark.skipif(sys.platform != "win32", reason="Job Objects are Windows's")
def test_the_command_is_in_its_job_before_it_runs(demo, tmp_path, monkeypatch):
    """Putting a process in its job takes a second here, longer than the command takes to
    start a child: a command that ran before it was in its job would have started that
    child outside it, and closing the job at the command's exit would leave it running."""
    from moxi import _win
    from moxi import proc as mproc

    assign = _win.Job.assign

    def slow(self, pid):
        time.sleep(1.0)
        assign(self, pid)
    monkeypatch.setattr(_win.Job, "assign", slow)
    pidfile = tmp_path / "grandchild"
    assert run.main(["--record", "demo/daemon", "--stop", "group", "--", *py(f"""
        import pathlib, subprocess, sys
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
        pathlib.Path({str(pidfile)!r}).write_text(str(child.pid))
        """)]) == 0
    grandchild = mproc.identity(int(pidfile.read_text()))
    try:
        _wait_for(lambda: grandchild is None or not mproc.alive(grandchild))
    finally:
        if grandchild is not None and mproc.alive(grandchild):
            os.kill(grandchild.pid, signal.SIGTERM)


@pytest.mark.skipif(sys.platform != "win32", reason="Job Objects are Windows's")
@pytest.mark.parametrize("stop,survives", [("group", False), ("process", True)])
def test_a_timer_runs_detached_child_outlives_the_run_only_with_stop_process(
        demo, tmp_path, stop, survives):
    """A timer's run whose command starts a detached child and exits: the gate exits after
    it and closes its kill-on-close job; with `--stop process` the child lives on."""
    from moxi import proc as mproc

    config.set_value("demo", "rows.backup", value=True, by="cli")
    pidfile = tmp_path / "child"
    command = py(f"""
        import pathlib, sys
        from moxi import proc
        pid = proc.spawn([sys.executable, "-c", "import time; time.sleep(60)"],
                         detached=True)
        pathlib.Path({str(pidfile)!r}).write_text(str(pid))
        """)
    done = subprocess.run([*GATE, "--if", "demo.rows.backup", "--record", "demo/backup",
                           "--stop", stop, "--", *command], timeout=60)
    assert done.returncode == 0
    # None: the child had already ended when its pid was read.
    child = mproc.identity(int(pidfile.read_text()))
    time.sleep(1)
    try:
        assert (child is not None and mproc.alive(child)) is survives
    finally:
        if child is not None and mproc.alive(child):
            os.kill(child.pid, signal.SIGTERM)


# -- the wrap forms ----------------------------------------------------------------------

COND = ["--if", "demo.rows.backup", "--record", "demo/backup", "--condition"]
RESULT = ["--record", "demo/backup", "--result"]


def stamp() -> Path:
    return run.stamp_path("demo", "backup")


def test_condition_off_writes_off_and_exits_1(demo):
    assert run.main(COND) == 1
    assert [(r["unit"], r["result"], r["exit"]) for r in lines()] == [
        ("demo/backup", "off", 0)]
    assert not stamp().exists()


def test_condition_on_writes_the_stamp_and_exits_0(demo):
    config.set_value("demo", "rows.backup", value=True, by="cli")
    assert run.main(COND) == 0
    assert lines() == []
    held = json.loads(stamp().read_text())
    assert held["at"].endswith("Z") and isinstance(held["mono"], float)
    assert "invocation" not in held            # not run by systemd
    assert stamp().parent == paths.core().runtime_dir() / "units"


@pytest.mark.parametrize("text", ["[rows\n", '[rows]\nbackup = "yes"\n', "rows = 1\n"])
def test_condition_unreadable_writes_unreadable_and_exits_255(demo, text):
    write_config(demo, text)
    assert run.main(COND) == 255
    assert [(r["result"], r["exit"]) for r in lines()] == [("unreadable", 3)]


def test_condition_removes_a_stale_stamp_first(demo):
    files.atomic_write(stamp(), json.dumps({"at": "2026-01-01T00:00:00Z", "mono": 1.0}))
    assert run.main(COND) == 1                 # off
    assert not stamp().exists()
    assert run.main(RESULT) == 0             # so --result counts nothing more
    assert [r["result"] for r in lines()] == ["off"]


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0,
                    reason="POSIX permission bits; root writes anyway")
def test_condition_that_cannot_write_its_stamp_is_not_started_and_255(demo):
    config.set_value("demo", "rows.backup", value=True, by="cli")
    units = stamp().parent
    units.mkdir(parents=True)
    units.chmod(0o500)
    try:
        assert run.main(COND) == 255
    finally:
        units.chmod(0o700)
    assert [(r["result"], r["exit"]) for r in lines()] == [("not-started", 127)]


def test_result_with_no_stamp_writes_nothing(demo, monkeypatch):
    monkeypatch.setenv("SERVICE_RESULT", "success")
    monkeypatch.setenv("EXIT_CODE", "exited")
    monkeypatch.setenv("EXIT_STATUS", "0")
    assert run.main(RESULT) == 0
    assert lines() == []


def started(seconds_ago: float = 0.5) -> None:
    files.atomic_write(stamp(), json.dumps({"at": "2026-10-30T09:00:00Z",
                                            "mono": time.monotonic() - seconds_ago}))


@pytest.mark.parametrize("variables,want", [
    ({"SERVICE_RESULT": "exit-code", "EXIT_CODE": "exited", "EXIT_STATUS": "4"}, ("ran", 4)),
    ({"SERVICE_RESULT": "success", "EXIT_CODE": "exited", "EXIT_STATUS": "0"}, ("ran", 0)),
    ({"SERVICE_RESULT": "signal", "EXIT_CODE": "killed", "EXIT_STATUS": "TERM"}, ("ran", 143)),
    ({"SERVICE_RESULT": "core-dump", "EXIT_CODE": "dumped", "EXIT_STATUS": "SEGV"},
     ("ran", 128 + int(signal.SIGSEGV))),
    ({"SERVICE_RESULT": "signal", "EXIT_CODE": "killed", "EXIT_STATUS": "9"}, ("ran", 137)),
    ({"SERVICE_RESULT": "resources"}, ("not-started", 127)),
])
def test_result_with_a_stamp_writes_the_line_from_systemd(demo, monkeypatch, variables,
                                                          want):
    for name, value in variables.items():
        monkeypatch.setenv(name, value)
    started(0.5)
    assert run.main(RESULT) == 0
    [line] = lines()
    assert (line["result"], line["exit"]) == want
    assert line["at"] == "2026-10-30T09:00:00Z" and line["seconds"] >= 0.5
    assert line["service_result"] == variables["SERVICE_RESULT"]
    assert not stamp().exists()


def test_result_after_a_later_condition_skipped_writes_nothing(demo, monkeypatch):
    monkeypatch.setenv("SERVICE_RESULT", "exec-condition")
    monkeypatch.setenv("EXIT_CODE", "exited")
    monkeypatch.setenv("EXIT_STATUS", "1")
    started()
    assert run.main(RESULT) == 0
    assert lines() == [] and not stamp().exists()


def test_result_with_a_stamp_it_cannot_read_writes_nothing_and_exits_0(demo):
    files.atomic_write(stamp(), "not json")
    assert run.main(RESULT) == 0
    assert lines() == [] and not stamp().exists()


def test_an_off_run_is_counted_once(demo, monkeypatch):
    assert run.main(COND) == 1
    monkeypatch.setenv("SERVICE_RESULT", "exec-condition")
    assert run.main(RESULT) == 0
    assert [r["result"] for r in lines()] == ["off"]


def test_an_on_run_is_counted_once_as_systemd_runs_the_pair(demo):
    config.set_value("demo", "rows.backup", value=True, by="cli")
    assert gate(*COND).returncode == 0
    env = {**os.environ, "SERVICE_RESULT": "exit-code", "EXIT_CODE": "exited",
           "EXIT_STATUS": "4"}
    assert gate(*RESULT, env=env).returncode == 0
    [line] = lines()
    assert (line["unit"], line["result"], line["exit"]) == ("demo/backup", "ran", 4)


# -- the gate's joins with the backends ------------------------------------------------------
# Each backend writes the gate's command line into its unit, and the Task Scheduler backend
# reads the runtime file the gate writes. These tests read one side through the other, so a
# change on either side alone fails here.

#: A command whose words each need quoting somewhere.
ODD = ("/opt/env/bin/moxi-demo-snap", "a b", "50%", "$HOME", 'q"x', "back\\slash", "it's")


def _windows_split(line: str) -> list[str]:
    """A command line split by `CommandLineToArgvW`'s rules, as far as `list2cmdline`
    output needs them."""
    out, word, have, quoted, i = [], [], False, False, 0
    while i < len(line):
        ch = line[i]
        if ch == "\\":
            j = i
            while j < len(line) and line[j] == "\\":
                j += 1
            count = j - i
            if j < len(line) and line[j] == '"':
                word.append("\\" * (count // 2))
                if count % 2:
                    word.append('"')
                    j += 1
                i, have = j, True
                continue
            word.append("\\" * count)
            i, have = j, True
            continue
        if ch == '"':
            quoted, have = not quoted, True
        elif ch in " \t" and not quoted:
            if have:
                out.append("".join(word))
            word, have = [], False
        else:
            word.append(ch)
            have = True
        i += 1
    if have:
        out.append("".join(word))
    return out


def _systemd_split(line: str) -> list[str]:
    """An `Exec*=` value split back into its words (no C escapes in these lines)."""
    import shlex

    return [w.replace("$$", "$").replace("%%", "%") for w in shlex.split(line)]


@pytest.fixture
def scripts(demo, tmp_path, monkeypatch):
    """A scripts directory holding the `moxi` gate, `python` and `pythonw.exe`, with a space
    in its path."""
    where = tmp_path / "bin with space"
    where.mkdir()
    for name in ("moxi", "moxi.exe", "python", "pythonw.exe"):
        (where / name).write_text("")
        (where / name).chmod(0o755)
    monkeypatch.setattr(paths, "_scripts", lambda: where)
    monkeypatch.setattr(paths, "python", lambda: where / "python")
    return where


def _gate_words(backend: str, spec) -> list[str]:
    """The gate's own arguments, after `moxi run`, as `backend` writes them for `spec`."""
    import plistlib
    import re
    import xml.etree.ElementTree as ET

    from moxi.units._launchd import LaunchdBackend
    from moxi.units._schtasks import NS, SchtasksBackend
    from moxi.units._systemd import SystemdBackend

    if backend == "systemd":
        [group] = SystemdBackend(root=paths.core().state_dir() / "units").render(spec)
        service = dict((p.suffix, text) for p, text in group.files)[".service"]
        words = _systemd_split(re.search(r"^ExecStart=(.*)$", service, re.M)[1])
        assert words[:2] == [str(paths.script("moxi")), "run"]
        return words[2:]
    if backend == "launchd":
        [group] = LaunchdBackend(agents=paths.core().state_dir() / "agents",
                                 uid=501).render(spec)
        words = plistlib.loads(group.files[0][1].encode())["ProgramArguments"]
        assert words[:2] == [str(paths.script("moxi")), "run"]
        return words[2:]
    [group] = SchtasksBackend(user="PC\\ana").render(spec)
    root = ET.fromstring(group.files[0][1].encode("utf-16"))
    words = _windows_split(root.find(f"{{{NS}}}Actions/{{{NS}}}Exec/{{{NS}}}Arguments").text)
    assert words[:4] == ["-P", "-m", "moxi", "run"]
    return words[4:]


def _spec(kind: str, command=ODD, **kw):
    from moxi.units._backend import Schedule, Spec

    if kind == "timer":
        kw.setdefault("schedule", Schedule(every=5))
        kw.setdefault("switch", "rows.backup")
    return Spec(module="demo", name="snap" if kind == "timer" else "relay", kind=kind,
                command=tuple(command), doc=kind, entry={}, **kw)


@pytest.mark.parametrize("backend", ["systemd", "launchd", "schtasks"])
def test_each_backends_timer_line_parses_in_the_gate(scripts, backend):
    from moxi.units._schtasks import SchtasksBackend

    args = run.parse(_gate_words(backend, _spec("timer")))
    log = str(SchtasksBackend.log_path("demo", "snap")) if backend == "schtasks" else None
    assert (args.switch, args.module, args.name, args.argv, args.log) == (
        ("demo", "rows.backup"), "demo", "snap", ODD, log)
    assert (args.restart, args.runtime, args.stop, args.condition, args.result) == (
        False, False, "group", False, False)


@pytest.mark.parametrize("stop", ["group", "process"])
def test_the_task_scheduler_daemon_line_parses_in_the_gate(scripts, stop):
    from moxi.units._schtasks import SchtasksBackend

    args = run.parse(_gate_words("schtasks", _spec("daemon", stop=stop)))
    assert (args.switch, args.module, args.name, args.argv) == (None, "demo", "relay", ODD)
    assert (args.log, args.restart, args.runtime, args.stop) == (
        str(SchtasksBackend.log_path("demo", "relay")), True, True, stop)


def test_the_runtime_file_the_gate_writes_reads_live_in_the_task_scheduler_backend(
        scripts, tmp_path):
    from moxi.units._schtasks import SchtasksBackend

    backend = SchtasksBackend(user="PC\\ana")
    task = backend.task("demo", "relay")
    pid_file, stop_file = tmp_path / "pid", tmp_path / "stop"
    child = (f"import os, pathlib, time; pathlib.Path({str(pid_file)!r})"
             f".write_text(str(os.getpid())); p = pathlib.Path({str(stop_file)!r}); "
             "[time.sleep(0.05) for _ in range(600) if not p.exists()]")
    words = _gate_words("schtasks", _spec("daemon", command=(BASE_PY, "-c", child)))
    runtime = backend.runtime_file("demo", "relay")
    proc = subprocess.Popen([PY, "-m", "moxi", "run", *words])
    try:
        for _ in range(400):
            if pid_file.exists() and pid_file.read_text() and runtime.exists():
                break
            time.sleep(0.025)
        assert backend.running([task], None) == frozenset({task})
        assert backend._runtime("demo", "relay")[0] == int(pid_file.read_text())
        stop_file.write_text("")
        assert proc.wait(timeout=30) == 0
    finally:
        stop_file.write_text("")
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    assert not runtime.exists()
    assert backend.running([task], None) == frozenset()


# -- the pause ---------------------------------------------------------------------------

def entry(until, **more) -> dict:
    return {"until": until, "by": {"comms": "tester"}, "at": time.time(), "why": "", **more}


def pause(name: str, *entries: dict, text: str | None = None) -> Path:
    path = run.pause_path("demo", name)
    files.atomic_write(path, text if text is not None else json.dumps({"entries": list(entries)}))
    return path


ON_ARGV = ["--if", "demo.snapshot.enabled", "--record", "demo/snapshot", "--"]


@pytest.fixture
def on(demo):
    config.set_value("demo", "snapshot.enabled", value=True, by="cli")
    config.set_value("demo", "rows.backup", value=True, by="cli")
    return demo


def marked(tmp_path) -> tuple[list[str], Path]:
    marker = tmp_path / "ran"
    return [PY, "-c", f"open({str(marker)!r}, 'w')"], marker


@pytest.mark.parametrize("entries", [
    [entry(None)],                                             # kept
    [entry(time.time() + 3600)],                               # ahead
    [entry(time.time() - 60), entry(time.time() + 3600)],      # one past, one ahead
    [entry(time.time() + 60), entry(None, why="kept")],        # several
])
def test_a_standing_entry_runs_nothing_and_writes_one_paused_line(on, tmp_path, entries):
    pause("snapshot", *entries)
    command, marker = marked(tmp_path)
    assert run.main([*ON_ARGV, *command]) == 0
    assert not marker.exists()
    [line] = lines()
    assert (line["unit"], line["result"], line["exit"]) == ("demo/snapshot", "paused", 0)
    assert set(line) == {"unit", "at", "seconds", "result", "exit"}


@pytest.mark.parametrize("text", [None, '{"entries": []}'])
def test_no_record_an_empty_list_and_past_entries_run_on(on, tmp_path, text):
    if text is not None:
        pause("snapshot", text=text)
    pause("other", entry(None))                                # another unit's pause
    command, marker = marked(tmp_path)
    assert run.main([*ON_ARGV, *command]) == 0 and marker.exists()
    pause("snapshot", entry(time.time() - 1), entry(time.time() - 3600))
    marker.unlink()
    assert run.main([*ON_ARGV, *command]) == 0 and marker.exists()
    assert [r["result"] for r in lines()] == ["ran", "ran"]


def test_past_the_end_the_next_run_goes_on_with_nobody_acting(on, tmp_path):
    pause("snapshot", entry(time.time() + 1.5))
    command, marker = marked(tmp_path)
    assert run.main([*ON_ARGV, *command]) == 0 and not marker.exists()
    time.sleep(1.6)
    assert run.main([*ON_ARGV, *command]) == 0 and marker.exists()
    assert [r["result"] for r in lines()] == ["paused", "ran"]


@pytest.mark.parametrize("text", [
    '{"entries": [{"until": nu',                               # half a file
    "[]", '{"entries": {}}', '{"other": []}',
    '{"entries": [1]}',
    '{"entries": [{"until": "soon", "by": {}, "at": 1, "why": ""}]}',
    '{"entries": [{"until": true, "by": {}, "at": 1, "why": ""}]}',
    '{"entries": [{"until": Infinity, "by": {}, "at": 1, "why": ""}]}',
    pytest.param('{"entries": [{"until": 1' + "0" * 400 + ', "by": {}, "at": 1, "why": ""}]}',
                 id="until-too-large"),
    pytest.param('{"entries": [{"until": null, "by": {}, "at": 1' + "0" * 400
                 + ', "why": ""}]}', id="at-too-large"),
    pytest.param("[" * 200000, id="nested-too-deep"),
    '{"entries": [{"by": {}, "at": 1, "why": ""}]}',
    '{"entries": [{"until": null, "by": {"comms": 1}, "at": 1, "why": ""}]}',
    '{"entries": [{"until": null, "by": {}, "at": "now", "why": ""}]}',
    '{"entries": [{"until": null, "by": {}, "at": 1}]}',
    "\xff",
])
def test_a_record_that_cant_be_read_runs_nothing_and_names_its_file(on, tmp_path, text,
                                                                     capsys):
    path = pause("snapshot", text=text)
    command, marker = marked(tmp_path)
    assert run.main([*ON_ARGV, *command]) == 3 and not marker.exists()
    [line] = lines()
    assert (line["result"], line["exit"], line["pause_file"]) == ("unreadable", 3, str(path))
    assert str(path) in capsys.readouterr().err
    pause("backup", text=text)
    assert run.main(COND) == 255
    assert [(r["result"], r.get("pause_file")) for r in lines()][1:] == [
        ("unreadable", str(run.pause_path("demo", "backup")))]


def test_an_unreadable_config_names_no_pause_file(demo):
    write_config(demo, "[snapshot\n")
    assert run.main([*ON_ARGV, PY, "-c", "pass"]) == 3
    assert "pause_file" not in lines()[0]


def test_a_timer_that_is_off_reads_off_whatever_its_pause(demo, tmp_path):
    pause("snapshot", entry(None))
    command, _ = marked(tmp_path)
    assert run.main([*ON_ARGV, *command]) == 0
    pause("snapshot", text="{")
    assert run.main([*ON_ARGV, *command]) == 0
    assert [r["result"] for r in lines()] == ["off", "off"]


def test_a_timer_with_no_switch_is_paused_too(demo, tmp_path):
    pause("user-row", entry(None))
    command, marker = marked(tmp_path)
    assert run.main(["--record", "demo/user-row", "--", *command]) == 0
    assert not marker.exists() and lines()[0]["result"] == "paused"


def test_a_daemons_gate_never_looks(demo, tmp_path):
    pause("snapshot", entry(None))
    command, marker = marked(tmp_path)
    assert run.main(["--record", "demo/snapshot", "--restart", "--", *command]) == 0
    assert marker.exists()
    pause("snapshot", text="{")
    assert run.main(["--record", "demo/snapshot", "--restart", "--", PY, "-c", "pass"]) == 0
    assert [r["result"] for r in lines()] == ["ran", "ran"]


def test_condition_paused_writes_paused_and_exits_1_and_result_counts_nothing(on):
    pause("backup", entry(time.time() + 3600))
    files.atomic_write(stamp(), json.dumps({"at": "2026-01-01T00:00:00Z", "mono": 1.0}))
    assert run.main(COND) == 1
    assert not stamp().exists()               # the stale stamp went first
    assert run.main(RESULT) == 0
    assert [(r["unit"], r["result"], r["exit"]) for r in lines()] == [
        ("demo/backup", "paused", 0)]


def test_condition_past_the_end_runs(on):
    pause("backup", entry(time.time() - 1))
    assert run.main(COND) == 0 and stamp().exists() and lines() == []


def test_the_gate_reads_a_record_a_writer_keeps_replacing(on, tmp_path):
    """A writer replaces the record again and again beside gates that run: each reads
    the old list or the new one, never half of one, so none is unreadable."""
    import threading

    path = pause("snapshot", entry(None))
    stopped: list[bool] = []

    def write() -> None:
        flip = False
        while not stopped:
            flip = not flip
            body = {"entries": [entry(None, why="x" * 4000)] if flip else []}
            files.update(path, lambda _old, body=body: json.dumps(body).encode())

    writer = threading.Thread(target=write)
    writer.start()
    try:
        for _ in range(8):
            done = gate(*ON_ARGV, PY, "-c", "pass")
            assert done.returncode == 0, done.stderr
    finally:
        stopped.append(True)
        writer.join()
    assert {r["result"] for r in lines()} <= {"ran", "paused"}
    assert len(lines()) == 8


# -- which unit's run ---------------------------------------------------------------------

def test_units_exports_the_gates_run_lookup_and_mark():
    assert units.run_unit is run.run_unit
    assert units.RUN_UNIT_ENV is run.RUN_UNIT_ENV


#: A command that writes what it is told and what `run_unit` answers, as JSON, to the path
#: in its first argument.
ASKS = textwrap.dedent("""\
    import json, os, pathlib, sys
    from moxi.run import run_unit
    pathlib.Path(sys.argv[1]).write_text(json.dumps(
        {"env": dict(os.environ), "unit": run_unit()}))
    """)


def told(path: Path) -> dict:
    return json.loads(path.read_text())


def test_the_command_is_told_its_run_and_finds_its_unit(demo, tmp_path):
    seen = tmp_path / "seen.json"
    assert run.main(["--record", "demo/snapshot", "--", PY, "-c", ASKS, str(seen)]) == 0
    answer = told(seen)
    assert answer["unit"] == "demo/snapshot"
    unit, pid, started = answer["env"]["MOXI_RUN_UNIT"].split(" ")
    from moxi import proc as mproc
    assert (unit, int(pid)) == ("demo/snapshot", os.getpid())
    assert float(started) == mproc.identity(os.getpid()).started


def test_a_gate_that_cant_read_itself_passes_on_no_mark(demo, tmp_path, monkeypatch):
    from moxi import proc as mproc

    monkeypatch.setattr(mproc, "identity", lambda pid: None)
    monkeypatch.setenv("MOXI_RUN_UNIT", f"demo/other {os.getpid()} 1.0")
    seen = tmp_path / "seen.json"
    assert run.main(["--record", "demo/snapshot", "--", PY, "-c", ASKS, str(seen)]) == 0
    assert "MOXI_RUN_UNIT" not in told(seen)["env"]


def test_the_restart_loop_names_one_run_in_each_start(demo, tmp_path, monkeypatch):
    monkeypatch.setattr(run._Stopper, "sleep", lambda self, s: False)
    count = tmp_path / "count"
    code = run.main(["--record", "demo/daemon", "--restart", "--", *py(f"""
        import os, pathlib, sys
        p = pathlib.Path({str(count)!r})
        p.write_text((p.read_text() if p.exists() else "") + os.environ["MOXI_RUN_UNIT"] + "\\n")
        sys.exit(0 if len(p.read_text().splitlines()) == 2 else 1)
        """)])
    assert code == 0
    first, second = count.read_text().splitlines()
    assert first == second and first.startswith(f"demo/daemon {os.getpid()} ")


def test_a_run_that_is_off_or_paused_loads_no_process_reader(on, tmp_path):
    pause("backup", entry(None))
    code = textwrap.dedent("""\
        import sys
        from moxi.run import main
        codes = [main(["--if", "demo.rows.missing", "--record", "demo/missing", "--",
                       sys.executable, "-c", "pass"]),
                 main(["--record", "demo/backup", "--", sys.executable, "-c", "pass"])]
        loaded = [m for m in ("moxi.proc", "psutil") if m in sys.modules]
        print(codes, loaded)
        """)
    done = subprocess.run([PY, "-I", "-c", code], capture_output=True, text=True,
                          timeout=60, check=True)
    assert done.stdout.strip() == "[0, 0] []"
    assert [r["result"] for r in lines()] == ["off", "paused"]


def _mark(pid: int, started: float, unit: str = "demo/snapshot") -> dict:
    return {**os.environ, "MOXI_RUN_UNIT": f"{unit} {pid} {started!r}"}


def test_a_mark_names_its_unit_only_while_its_gate_runs(demo):
    from moxi import proc as mproc

    me = mproc.identity(os.getpid())
    assert run.run_unit(_mark(me.pid, me.started)) == "demo/snapshot"
    # The same number given to a later process: its start differs.
    assert run.run_unit(_mark(me.pid, me.started - 3600)) is None
    assert run.run_unit(_mark(me.pid, me.started + 3600)) is None
    assert run.run_unit({**os.environ}) is None


@pytest.mark.parametrize("value", [
    "", "demo/snapshot", "demo/snapshot 1", "demo/snapshot x 1.0", "demo 1 1.0",
    "Demo/snapshot 1 1.0", "demo/snapshot 0 1.0", "demo/snapshot -1 1.0",
    "demo/snapshot 1 nan", "demo/snapshot 1 inf", "demo/snapshot  1 1.0",
    "demo/snapshot 1 1.0 more",
])
def test_a_mark_that_is_not_the_gate_s_names_no_unit(demo, value):
    assert run.run_unit({**os.environ, "MOXI_RUN_UNIT": value}) is None


@POSIX
def test_a_killed_gate_s_command_is_in_no_run(demo, tmp_path):
    import psutil

    seen, after, go = tmp_path / "seen.json", tmp_path / "after.json", tmp_path / "go"
    command = py(f"""
        import json, os, pathlib, time
        from moxi.run import run_unit
        part = pathlib.Path({str(seen) + '.part'!r})
        part.write_text(json.dumps(dict(os.environ)))
        os.replace(part, {str(seen)!r})
        deadline = time.monotonic() + 60
        while not pathlib.Path({str(go)!r}).exists():
            if time.monotonic() >= deadline:
                raise SystemExit("timed out waiting for the test")
            time.sleep(0.02)
        part = pathlib.Path({str(after) + '.part'!r})
        part.write_text(json.dumps(run_unit()))
        os.replace(part, {str(after)!r})
        """)
    argv = [*GATE, "--record", "demo/snapshot", "--", *command]
    gate_proc = subprocess.Popen(argv)
    try:
        _wait_for(seen.exists)
        env = json.loads(seen.read_text())
        assert run.run_unit(env) == "demo/snapshot"
        assert psutil.Process(gate_proc.pid).cmdline()[1:] == argv[1:]
        gate_proc.kill()
        assert gate_proc.wait(timeout=20) == -signal.SIGKILL
    finally:
        go.touch()
        gate_proc.wait(timeout=20)
    _wait_for(after.exists)
    assert json.loads(after.read_text()) is None


def test_a_child_that_outlives_its_gate_is_in_no_run(demo, tmp_path):
    """A timer's run whose command leaves a child behind: the child asks while the run is
    on, then again once the gate has ended, and gets the unit only the first time."""
    during, after, go = tmp_path / "during.json", tmp_path / "after.json", tmp_path / "go"
    child = textwrap.dedent(f"""\
        import json, os, pathlib, time
        from moxi.run import run_unit
        pathlib.Path({str(during)!r}).write_text(json.dumps(run_unit()))
        for _ in range(1200):
            if pathlib.Path({str(go)!r}).exists():
                break
            time.sleep(0.05)
        pathlib.Path({str(after)!r}).write_text(json.dumps(run_unit()))
        """)
    command = py(f"""
        import pathlib, sys, time
        from moxi import proc
        proc.spawn([sys.executable, "-c", {child!r}], detached=True)
        for _ in range(1200):
            if pathlib.Path({str(during)!r}).exists():
                break
            time.sleep(0.05)
        """)
    done = subprocess.run([*GATE, "--record", "demo/snapshot", "--stop", "process", "--",
                           *command], timeout=90)
    assert done.returncode == 0
    go.write_text("")
    _wait_for(after.exists, 60)
    assert json.loads(during.read_text()) == "demo/snapshot"
    assert json.loads(after.read_text()) is None


INVOCATION = "6f1c9d0b2a6e4c0d9a3b1e2f4c5d6e7f"


def test_a_wrapped_run_is_found_by_its_invocation_until_its_result(on, monkeypatch):
    monkeypatch.setenv("INVOCATION_ID", INVOCATION)
    assert run.main(COND) == 0
    assert json.loads(stamp().read_text())["invocation"] == INVOCATION
    assert run.run_unit({**os.environ}) == "demo/backup"
    assert run.run_unit({**os.environ, "INVOCATION_ID": "0" * 32}) is None
    monkeypatch.setenv("SERVICE_RESULT", "success")
    monkeypatch.setenv("EXIT_CODE", "exited")
    monkeypatch.setenv("EXIT_STATUS", "0")
    assert run.main(RESULT) == 0
    assert run.run_unit({**os.environ}) is None


def test_a_result_that_cannot_unlink_the_stamp_empties_it(on, monkeypatch):
    monkeypatch.setenv("INVOCATION_ID", INVOCATION)
    monkeypatch.setenv("SERVICE_RESULT", "exit-code")
    monkeypatch.setenv("EXIT_CODE", "exited")
    monkeypatch.setenv("EXIT_STATUS", "4")
    assert run.main(COND) == 0
    assert run.run_unit() == "demo/backup"
    path = stamp()
    unlink = os.unlink

    def unlink_elsewhere(file, *args, **kwargs):
        if file == path:
            raise PermissionError("cannot unlink the start stamp")
        return unlink(file, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "unlink", unlink_elsewhere)
        assert run.main(RESULT) == 0
    assert path.read_bytes() == b""
    assert run.run_unit() is None
    [line] = lines()
    assert (line["result"], line["exit"], line["service_result"]) == ("ran", 4, "exit-code")


def test_a_skipped_wrapped_run_is_in_no_run(demo, monkeypatch):
    monkeypatch.setenv("INVOCATION_ID", INVOCATION)
    assert run.main(COND) == 1                     # off
    assert run.run_unit({**os.environ}) is None


def test_the_next_condition_ends_a_stale_stamp_s_run(on, monkeypatch):
    """A run whose `--result` never ran leaves its stamp; what it left running is in no
    run once the next run starts."""
    monkeypatch.setenv("INVOCATION_ID", INVOCATION)
    assert run.main(COND) == 0
    monkeypatch.setenv("INVOCATION_ID", "1" * 32)
    assert run.main(COND) == 0
    assert run.run_unit({**os.environ, "INVOCATION_ID": INVOCATION}) is None
    assert run.run_unit({**os.environ}) == "demo/backup"


def test_a_dead_mark_falls_back_to_the_invocation(on, monkeypatch):
    from moxi import proc as mproc

    monkeypatch.setenv("INVOCATION_ID", INVOCATION)
    assert run.main(COND) == 0
    me = mproc.identity(os.getpid())
    assert run.run_unit(_mark(me.pid, me.started - 3600, "demo/other")) == "demo/backup"
    assert run.run_unit(_mark(me.pid, me.started, "demo/other")) == "demo/other"


def test_only_a_start_stamp_names_a_unit(demo):
    units_dir = run.stamp_path("demo", "backup").parent
    held = json.dumps({"at": "2026-01-01T00:00:00Z", "mono": 1.0, "invocation": INVOCATION})
    # The two with a capital differ from the real stamp in more than case: where the file
    # system ignores case, the real one would be written into them and keep their name.
    for file_name in ("demo-backup.json", "demo.start", "Demo-other.start",
                      "demo-Other.start", "demo-backup.start.part"):
        files.atomic_write(units_dir / file_name, held)
    files.atomic_write(units_dir / "demo-broken.start", "{not json")
    files.atomic_write(units_dir / "demo-listed.start", json.dumps([INVOCATION]))
    (units_dir / "demo-folder.start").mkdir()
    env = {**os.environ, "INVOCATION_ID": INVOCATION}
    assert run.run_unit(env) is None
    for record in ({}, {"at": 0, "mono": 1.0}, {"at": "2026-01-01T00:00:00Z", "mono": []}):
        files.atomic_write(stamp(), json.dumps({**record, "invocation": INVOCATION}))
        assert run.run_unit(env) is None
    files.atomic_write(units_dir / "demo-backup.start", held)
    assert run.run_unit(env) == "demo/backup"
    assert run.run_unit({**os.environ, "INVOCATION_ID": ""}) is None


# -- the core's stores, and the import cost ----------------------------------------------

def test_the_core_store_names_agree():
    from moxi import doctor, modules

    assert run.RUNS_FILE in modules.CORE_STATE_FILES
    assert run.RUNS_FILE + ".1" in modules.CORE_STATE_FILES
    assert doctor.RECORDS_FILE in modules.CORE_STATE_FILES
    assert modules.CORE_STATE_DIRS == (run.LOGS_DIR,)
    assert run.runs_path("demo") == paths.Layout("demo").state_dir() / "runs.jsonl"


def test_the_gate_imports_only_what_it_needs():
    code = textwrap.dedent("""\
        import sys
        import moxi.run
        heavy = ("psutil", "tomlkit", "moxi._vendor.tomlkit", "packaging", "asyncio",
                 "sqlite3", "moxi.config", "moxi.modules", "moxi.units", "moxi.doctor",
                 "argparse", "moxi.proc")
        print(" ".join(m for m in heavy if m in sys.modules))
        """)
    done = subprocess.run([PY, "-I", "-c", code], capture_output=True, text=True,
                          check=True)
    assert done.stdout.strip() == ""
