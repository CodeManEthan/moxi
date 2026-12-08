"""Each way a check's run ends, through `checking.check` with real processes, and when
its place of the machine's check lock frees: a normal end, a timeout, an interrupt of
the rounds process, and the rounds process killed outright, that last on every system.
Also what `check.ran` says of the place, and `--no-wait` with two places. Every lock is
in the test's own state folder."""

from __future__ import annotations

import json
import os
import shlex
import signal
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from moxi import config, proc
from moxi_dev.testing import PROC_WAIT_S, wait_for
from test_check import ROUND, build, declare, ran, repo  # noqa: F401 -- fixtures
from test_check_slots import hold

from moxi_rounds import check_line, checking, settings
from moxi_rounds.errors import Refused, RoundsError

POSIX = pytest.mark.skipif(sys.platform == "win32",
                           reason="POSIX signals, sessions and environments")
PY = sys.executable
PASS = "print('the check passed')"
#: Ends a process outright: SIGKILL, or on Windows, where there is none, TerminateProcess.
KILL = getattr(signal, "SIGKILL", signal.SIGTERM)

#: A leftover: it names itself in the file `argv[1]` (pid, start time and the tag its
#: environment carries), then sleeps; on SIGINT or SIGTERM it writes, beside that file,
#: the signal's name and whether the holder record `argv[2]` was still there, and exits.
LEFTOVER = textwrap.dedent("""
    import json, os, signal, sys, time
    from moxi import proc
    path, holder = sys.argv[1], sys.argv[2]
    def stop(signum, frame):
        with open(path + ".signal", "w", encoding="utf-8") as fh:
            json.dump({"signal": signal.Signals(signum).name,
                       "held": os.path.exists(holder)}, fh)
        sys.exit(0)
    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        json.dump({"pid": os.getpid(), "started": proc.identity(os.getpid()).started,
                   "tag": os.environ.get(proc.RUN_TAG_ENV)}, fh)
    os.replace(path + ".tmp", path)
    time.sleep(120)
    """)

#: A rounds process that runs the check of B1 in the round `argv[1]`.
ROUNDS = textwrap.dedent("""
    import sys
    from moxi_rounds import checking
    checking.check(sys.argv[1], "B1", by="coder")
    """)


def holder_path() -> Path:
    return check_line.holder_file(checking.lock_file())


def command(out: Path, *, setsid: bool, then: str = "", trap: bool = False) -> str:
    """A check's command: it starts a leftover (in a session of its own when `setsid`),
    waits until the leftover has named itself, runs `then`, and ends. With `trap` the
    command itself writes `first.signal` on SIGINT and exits."""
    return textwrap.dedent(f"""
        import os, pathlib, signal, subprocess, sys, time
        out = pathlib.Path({str(out)!r})
        def stop(signum, frame):
            (out / "first.signal").write_text(signal.Signals(signum).name)
            sys.exit(3)
        if {trap!r}:
            signal.signal(signal.SIGINT, stop)
        subprocess.Popen([sys.executable, "-c", {LEFTOVER!r}, str(out / "left"),
                          {str(holder_path())!r}], start_new_session={setsid!r})
        while not (out / "left").exists():
            time.sleep(0.01)
        (out / "first").write_text(str(os.getpid()))
        """) + textwrap.dedent(then)


@pytest.fixture
def out(tmp_path):
    """The folder a check's command and its leftover write what they are to."""
    found = tmp_path / "out"
    found.mkdir()
    return found


@pytest.fixture
def rounds_proc(fenced):
    """`rounds_proc(round)`: a real rounds process running the check of B1 in `round`;
    killed when the test ends if still running. Leftovers a test names are killed too
    (`rounds_proc.leftovers`)."""
    procs: list[subprocess.Popen] = []
    leftovers: list[proc.ProcId] = []

    def start(name: str, script: str = ROUNDS) -> subprocess.Popen:
        one = subprocess.Popen([PY, "-c", script, name])
        procs.append(one)
        return one

    start.leftovers = leftovers
    yield start
    for one in procs:
        if one.poll() is None:
            one.kill()
        one.wait(timeout=PROC_WAIT_S)
    for found in leftovers:
        if proc.alive(found):
            os.kill(found.pid, KILL)


def leftover(out: Path, name: str = "left") -> dict:
    """What the leftover wrote of itself, once it has."""
    path = out / name
    wait_for(path.exists, PROC_WAIT_S, what=f"{name} to name itself")
    return json.loads(path.read_text(encoding="utf-8"))


def ident(found: dict) -> proc.ProcId:
    return proc.ProcId(found["pid"], found["started"])


def signalled(out: Path, name: str = "left") -> dict:
    return json.loads((out / f"{name}.signal").read_text(encoding="utf-8"))


def end(found: proc.ProcId) -> None:
    """Kill the process `found` names, and wait until it no longer runs."""
    os.kill(found.pid, KILL)
    wait_for(lambda: not proc.alive(found), PROC_WAIT_S, what=f"pid {found.pid} to end")


def free_now() -> bool:
    """Whether a run takes the check lock now, without waiting: the place is let go at
    once."""
    try:
        with check_line.slot(checking.lock_file(), {**check_line.me(), "round": "x/y"},
                             wait=False):
            return True
    except check_line.NotFree:
        return False


# -- while rounds lives ------------------------------------------------------------------

@POSIX
@pytest.mark.parametrize("setsid", [False, True], ids=["group member", "tagged setsid"])
def test_a_normal_end_frees_the_place_only_after_its_leftover_is_ended(
        build, declare, out, setsid):
    path, _tree, _made = build
    declare(command(out, setsid=setsid))

    done = checking.check(ROUND, "B1", by="coder")

    assert done.exit_code == 0
    left = leftover(out)
    assert left["tag"] and not proc.alive(ident(left))
    assert signalled(out) == {"signal": "SIGINT", "held": True}
    assert not holder_path().exists() and free_now()
    assert ran(path)[0]["check_lock"] == 1


@POSIX
def test_a_timeout_ends_the_tagged_leftover_before_the_place_frees(build, declare, out):
    path, _tree, _made = build
    declare(command(out, setsid=True, then="time.sleep(60)"), timeout_s=1)

    done = checking.check(ROUND, "B1", by="coder")

    assert done.exit_code is None
    assert not proc.alive(ident(leftover(out)))
    assert signalled(out) == {"signal": "SIGINT", "held": True}
    assert not holder_path().exists() and free_now()


@POSIX
def test_an_interrupt_of_rounds_signals_the_run_first_and_frees_the_place_after(
        build, declare, out, rounds_proc):
    path, _tree, _made = build
    declare(command(out, setsid=True, then="time.sleep(60)", trap=True))
    rounds = rounds_proc(ROUND)
    left = leftover(out)
    rounds_proc.leftovers.append(ident(left))
    wait_for((out / "first").exists, PROC_WAIT_S, what="the command to start")

    rounds.send_signal(signal.SIGINT)

    assert rounds.wait(timeout=PROC_WAIT_S) != 0
    assert (out / "first.signal").read_text() == "SIGINT"
    assert signalled(out) == {"signal": "SIGINT", "held": True}
    assert not proc.alive(ident(left))
    assert not holder_path().exists() and free_now()
    assert ran(path) == []
    assert check_line.tickets(checking.lock_file()) == []


# -- rounds killed outright --------------------------------------------------------------

def _kill_rounds(rounds: subprocess.Popen) -> None:
    rounds.kill()
    rounds.wait(timeout=PROC_WAIT_S)


def _named_run() -> dict:
    """The holder record, once it names its run's first process."""
    return wait_for(lambda: (found := check_line.read_holder(checking.lock_file()))
                    and "run_pid" in found and found, PROC_WAIT_S,
                    what="the holder record to name the run")


@POSIX
def test_a_holder_killed_after_its_command_ended_lets_the_next_run_in_at_once(
        build, declare, out, rounds_proc):
    path, _tree, _made = build
    declare(f"import pathlib, time; pathlib.Path({str(out / 'first')!r}).write_text('x'); "
            "time.sleep(120)")
    rounds = rounds_proc(ROUND)
    record = _named_run()
    first = proc.ProcId(record["run_pid"], record["run_started"])
    rounds_proc.leftovers.append(first)
    wait_for((out / "first").exists, PROC_WAIT_S, what="the command to start")

    _kill_rounds(rounds)
    end(first)
    declare(PASS)

    done = checking.check(ROUND, "B1", by="coder", wait=False)

    assert done.passed
    assert [one["check_lock"] for one in ran(path)] == [1]
    assert not holder_path().exists()


def test_a_rounds_process_terminated_mid_run_frees_the_place_once_its_command_is_gone(
        build, declare, out, rounds_proc):
    """On every system. On Windows the command ends with the rounds process (its job);
    on Linux and macOS it outlives it and is ended here."""
    path, _tree, _made = build
    declare(f"import pathlib, time; pathlib.Path({str(out / 'first')!r}).write_text('x'); "
            "time.sleep(120)")
    rounds = rounds_proc(ROUND)
    record = _named_run()
    first = proc.ProcId(record["run_pid"], record["run_started"])
    rounds_proc.leftovers.append(first)
    wait_for((out / "first").exists, PROC_WAIT_S, what="the command to start")

    _kill_rounds(rounds)
    if sys.platform != "win32":
        end(first)
    wait_for(lambda: not proc.alive(first), PROC_WAIT_S, what="the command to end")
    declare(PASS)

    done = checking.check(ROUND, "B1", by="coder", wait=False)

    assert done.passed
    assert [one["check_lock"] for one in ran(path)] == [1]
    assert not holder_path().exists()


@POSIX
def test_a_holder_killed_while_its_command_and_a_tagged_child_run_keeps_the_place(
        build, declare, out, rounds_proc):
    path, _tree, _made = build
    declare(command(out, setsid=True, then="time.sleep(120)"))
    rounds = rounds_proc(ROUND)
    left = leftover(out)
    rounds_proc.leftovers.append(ident(left))
    record = _named_run()
    first = proc.ProcId(record["run_pid"], record["run_started"])
    rounds_proc.leftovers.append(first)

    _kill_rounds(rounds)
    assert check_line.orphan(checking.lock_file())["run_tag"] == left["tag"]
    with pytest.raises(Refused):
        checking.check(ROUND, "B1", by="coder", wait=False)

    end(first)  # the command has ended, its tagged child runs on
    assert check_line.orphan(checking.lock_file()) is not None
    with pytest.raises(Refused):
        checking.check(ROUND, "B1", by="coder", wait=False)

    end(ident(left))
    declare(PASS)
    assert checking.check(ROUND, "B1", by="coder", wait=False).passed
    assert [one["check_lock"] for one in ran(path)] == [1]


#: A rounds process that dies once its holder record is written and before its command
#: starts: in place of the command (the one run given a tag), it starts a leftover
#: carrying the run's tag, waits for it, then kills itself.
DIES_BEFORE_START = textwrap.dedent("""
    import os, signal, subprocess, sys, time
    from moxi import proc
    from moxi_rounds import checking
    left, holder, leftover = sys.argv[2], sys.argv[3], sys.argv[4]
    real = proc.run

    def dying(argv, **options):
        if "tag" not in options:  # git's reads before the run
            return real(argv, **options)
        env = dict(os.environ)
        env[proc.RUN_TAG_ENV] = options["tag"]
        subprocess.Popen([sys.executable, "-c", leftover, left, holder], env=env,
                         start_new_session=True)
        while not os.path.exists(left):
            time.sleep(0.01)
        os.kill(os.getpid(), signal.SIGKILL)

    proc.run = dying
    checking.check(sys.argv[1], "B1", by="coder")
    """)


@POSIX
def test_a_holder_killed_before_its_command_started_keeps_the_place_while_tagged(
        build, declare, out, rounds_proc):
    path, _tree, _made = build
    declare(PASS)
    rounds = subprocess.Popen([PY, "-c", DIES_BEFORE_START, ROUND, str(out / "left"),
                               str(holder_path()), LEFTOVER])
    left = leftover(out)
    rounds_proc.leftovers.append(ident(left))
    assert rounds.wait(timeout=PROC_WAIT_S) == -signal.SIGKILL

    record = check_line.read_holder(checking.lock_file())
    assert record["run_tag"] == left["tag"] and "run_pid" not in record
    with pytest.raises(Refused):
        checking.check(ROUND, "B1", by="coder", wait=False)

    end(ident(left))
    assert checking.check(ROUND, "B1", by="coder", wait=False).passed
    assert ran(path)[0]["check_lock"] == 1


# -- the record and --no-wait with two places --------------------------------------------

@pytest.fixture
def two_places(write_config, monkeypatch, tmp_path):
    """`two_places(code, available_mib)`: make `proj-a`'s check a script holding `code`
    with `memory_mib = 100`, two places of the check lock, and the free memory read as
    `available_mib`."""

    def configure(code: str, available_mib: int) -> None:
        script = tmp_path / "check.py"
        script.write_text(textwrap.dedent(code), encoding="utf-8")
        line = shlex.join([PY, str(script)])
        write_config(f"[check_lock]\nat_once = 2\n\n[projects.proj-a]\n"
                     f"check = {{ command = {json.dumps(line)}, memory_mib = 100 }}\n")
        monkeypatch.setattr(check_line, "available_mib", lambda: available_mib)

    return configure


def test_a_run_alone_records_its_place_and_no_reading(build, declare):
    path, _tree, _made = build
    declare(PASS)

    checking.check(ROUND, "B1", by="coder")

    [event] = ran(path)
    assert event["check_lock"] == 1
    assert "available_mib" not in event and "need_mib" not in event


def test_a_capped_run_records_its_figure(build, declare, config_file):
    path, _tree, _made = build
    config.set_value("moxi", "memory_cap.checks", value=True, by="test")
    declare(PASS)
    config_file.write_text(config_file.read_text(encoding="utf-8").replace(
        " }\n", ", memory_mib = 128 }\n"), encoding="utf-8")

    assert checking.check(ROUND, "B1", by="coder").passed

    [event] = ran(path)
    assert event["cap_mib"] == 128
    assert "cap_end" not in event


@POSIX
def test_a_check_a_watch_ends_for_memory_records_the_memory_end(build, declare,
                                                                 config_file):
    path, _tree, _made = build
    config.set_value("moxi", "memory_cap.checks", value=True, by="test")
    assert proc.cap_plan(proc.Cap(128)).backend == "watch"
    declare("import time\nheld = b'x' * (512 << 20)\ntime.sleep(60)\n", timeout_s=60)
    config_file.write_text(config_file.read_text(encoding="utf-8").replace(
        " }\n", ", memory_mib = 128 }\n"), encoding="utf-8")

    assert not checking.check(ROUND, "B1", by="coder").passed

    [event] = ran(path)
    assert event["exit_code"] < 0
    assert (event["cap_mib"], event["cap_end"]) == (128, "memory")


def test_a_required_check_with_no_memory_figure_refuses_before_the_lock(
        build, declare):
    path, _tree, _made = build
    declare(PASS)
    read = settings.load()
    config.set_value("moxi", "memory_cap.required", value=True, by="test")

    with pytest.raises(RoundsError, match="declares no memory_mib"):
        checking.check(ROUND, "B1", by="coder", settings=read)

    assert ran(path) == []
    assert not holder_path().exists()
    assert check_line.tickets(checking.lock_file()) == []


def test_a_run_beside_another_records_its_place_the_reading_and_the_need(
        build, two_places, holder):
    path, _tree, _made = build
    two_places(PASS, 5000)
    hold(holder, 1, memory_mib=100)

    assert checking.check(ROUND, "B1", by="coder").passed

    [event] = ran(path)
    assert (event["check_lock"], event["available_mib"], event["need_mib"],
            event["places_held"]) == (2, 5000, 200, 1)
    assert "reserved_mib" not in event and "measure" not in event


def test_a_run_beside_another_while_reserving_records_reserved_mib(
        build, write_config, holder, monkeypatch, tmp_path):
    path, _tree, _made = build
    lock_config(write_config, tmp_path, PASS,
                "at_once = 2\nneed_mib = 4096\nreserve_growth = true")
    monkeypatch.setattr(check_line, "available_mib", lambda: 9000)
    other = hold(holder, 1, memory_mib=7168)
    record = check_line.read_holder(checking.lock_file())
    holder_path().write_text(json.dumps({**record, "expect_mib": 5000, "use_mib": 1000}),
                             encoding="utf-8")

    assert checking.check(ROUND, "B1", by="coder").passed
    other.stdin.close()

    [event] = ran(path)
    assert (event["check_lock"], event["available_mib"], event["need_mib"],
            event["reserved_mib"]) == (2, 9000, 4096, 4000)
    assert event["measure"] == check_line.system_measure()


def test_a_run_beside_two_by_memory_records_places_held(build, write_config, holder,
                                                         monkeypatch, tmp_path):
    path, _tree, _made = build
    lock_config(write_config, tmp_path, PASS, "need_mib = 4096\nby_memory = true")
    monkeypatch.setattr(check_line, "available_mib", lambda: 9000)
    others = [hold(holder, k, memory_mib=7168) for k in (1, 2)]
    for k in (1, 2):
        place = check_line.slot_path(checking.lock_file(), k)
        record = check_line.read_holder(place)
        check_line.holder_file(place).write_text(
            json.dumps({**record, "expect_mib": 3000, "use_mib": 2000}), encoding="utf-8")

    assert checking.check(ROUND, "B1", by="coder").passed
    for other in others:
        other.stdin.close()

    [event] = ran(path)
    assert (event["check_lock"], event["available_mib"], event["need_mib"],
            event["reserved_mib"], event["places_held"]) == (3, 9000, 4096, 2000, 2)


def lock_config(write_config, tmp_path, code: str, lock_lines: str):
    """Write rounds' config: `proj-a`'s check a script holding `code`, with
    `memory_mib = 7168`, and `[check_lock]` holding `lock_lines`; its modification time
    moved on, so a file system whose clock is coarse still shows a rewrite."""
    script = tmp_path / "check.py"
    script.write_text(textwrap.dedent(code), encoding="utf-8")
    line = shlex.join([PY, str(script)])
    path = write_config(f"[check_lock]\n{lock_lines}\n\n[projects.proj-a]\n"
                        f"check = {{ command = {json.dumps(line)}, memory_mib = 7168 }}\n")
    found = path.stat()
    os.utime(path, ns=(found.st_atime_ns, found.st_mtime_ns + 1_000_000_000))


def test_a_check_whose_table_says_alone_runs_only_with_no_place_held(
        build, write_config, holder, monkeypatch, tmp_path):
    path, _tree, made = build
    script = tmp_path / "check.py"
    script.write_text(PASS, encoding="utf-8")
    line = shlex.join([PY, str(script)])
    write_config("[check_lock]\nat_once = 2\nneed_mib = 4096\n\n[projects.proj-a]\n"
                 f"check = {{ command = {json.dumps(line)}, memory_mib = 7168, "
                 "alone = true }\n")
    monkeypatch.setattr(check_line, "available_mib", lambda: 1_000_000)
    other = hold(holder, 1, memory_mib=7168)

    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder", wait=False)
    other.stdin.close()
    other.wait(PROC_WAIT_S)
    assert caught.value.unmet[0].reason.endswith(
        "; this check runs alone, so it starts once no place is held")
    assert ran(path) == []

    seen: list = []
    real = check_line.write_holder
    monkeypatch.setattr(check_line, "write_holder",
                        lambda place, found: (seen.append(dict(found)), real(place, found)))
    assert checking.check(ROUND, "B1", by="coder").passed
    [event] = ran(path)
    assert event["check_lock"] == 1 and "places_held" not in event
    assert seen[0]["alone"] is True
    assert Path(seen[0]["cwd"]) == Path(made.worktree)


def test_a_check_beside_another_reads_the_free_disk_of_its_worktree(
        build, write_config, holder, monkeypatch, tmp_path):
    path, _tree, made = build
    lock_config(write_config, tmp_path, PASS,
                "at_once = 2\nneed_mib = 4096\ndisk_need_mib = 2048")
    monkeypatch.setattr(check_line, "available_mib", lambda: 9000)
    read: list = []

    def disk_free_mib(where) -> int:
        read.append(where)
        return 4096

    monkeypatch.setattr(check_line, "disk_free_mib", disk_free_mib)
    other = hold(holder, 1, memory_mib=7168)

    assert checking.check(ROUND, "B1", by="coder").passed
    other.stdin.close()

    [event] = ran(path)
    assert (event["check_lock"], event["places_held"]) == (2, 1)
    assert read == [Path(made.worktree)]


def test_a_waiting_check_starts_when_need_mib_is_lowered_in_the_file(
        build, write_config, holder, monkeypatch, tmp_path):
    import threading

    path, _tree, _made = build
    monkeypatch.setattr(check_line, "LINE_POLL_S", 0.02)
    monkeypatch.setattr(check_line, "available_mib", lambda: 12000)
    lock_config(write_config, tmp_path, PASS, "at_once = 2\nneed_mib = 14592")
    other = hold(holder, 1, memory_mib=7168)
    said: list[str] = []
    done: list = []
    waiter = threading.Thread(target=lambda: done.append(
        checking.check(ROUND, "B1", by="coder", say=said.append)), daemon=True)
    waiter.start()
    try:
        wait_for(lambda: said, PROC_WAIT_S, what="the waiting line")
        assert "a second check needs 14.2G" in said[0]

        lock_config(write_config, tmp_path, PASS, "at_once = 2\nneed_mib = 10240")
        waiter.join(PROC_WAIT_S)
        assert done and done[0].passed
    finally:
        other.stdin.close()

    [event] = ran(path)
    assert (event["check_lock"], event["need_mib"], event["available_mib"]) == (
        2, 10240, 12000)
    assert said[-1].endswith("(11.7G available, 10.0G needed)")


def test_no_wait_with_both_places_held_is_refused_naming_each_holder(
        build, two_places, holder):
    path, _tree, made = build
    two_places(PASS, 5000)
    hold(holder, 1, memory_mib=100, name="proj-a/one")
    hold(holder, 2, memory_mib=100, name="proj-a/two")

    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder", wait=False)

    [unmet] = caught.value.unmet
    assert unmet.reason == (f"another check holds or waits for the machine's check lock "
                            f"{checking.lock_file()}: held by proj-a/one B1 for 0 min, "
                            "proj-a/two B1 for 0 min; 0 waiting")
    assert ran(path) == [] and not list(made.scratch.glob("check-*.log"))


def test_no_wait_short_of_memory_is_refused_with_the_reading_and_the_need(
        build, two_places, holder):
    path, _tree, _made = build
    two_places(PASS, 150)
    hold(holder, 1, memory_mib=100, name="proj-a/one")

    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder", wait=False)

    [unmet] = caught.value.unmet
    assert unmet.reason.endswith("held by proj-a/one B1 for 0 min; 0 waiting; "
                                 "0.1G available, 0.2G needed")
    assert ran(path) == []


# -- the test workers a check declares ---------------------------------------------------

#: A check that runs nothing, its words holding `{workers}` and `{memory_mib}`.
WORKERS_WORDS = [PY, "-c", "pass", "-n", "{workers}", "{memory_mib}"]


def workers_config(write_config, *, workers: str, lock_lines: str = "") -> None:
    """Make `proj-a` a queue project whose check and scoped check run `WORKERS_WORDS`,
    with `workers` in its check table, and `[check_lock]` holding `lock_lines`."""
    command = shlex.join(WORKERS_WORDS)
    write_config(f"[check_lock]\n{lock_lines}\n\n[projects.proj-a]\nland = \"queue\"\n"
                 f"check = {{ command = {json.dumps(command)}, "
                 f"scoped = {json.dumps(command + ' {base}')}{workers} }}\n")


@pytest.fixture
def seen(monkeypatch):
    """The fields of every ticket and holder record written: `(tickets, holders)`."""
    tickets: list[dict] = []
    holders: list[dict] = []
    original_take, original_write = check_line.take, check_line.write_holder

    def take(lock_path, fields):
        tickets.append(dict(fields))
        return original_take(lock_path, fields)

    def write_holder(lock_path, fields):
        holders.append(dict(fields))
        return original_write(lock_path, fields)

    monkeypatch.setattr(check_line, "take", take)
    monkeypatch.setattr(check_line, "write_holder", write_holder)
    return tickets, holders


@pytest.mark.parametrize("lock_lines", [
    "",
    "at_once = 2\nneed_mib = 4096\nreserve_growth = true\nby_package = true",
], ids=["the check lock at its defaults", "the check lock admitting by memory"])
@pytest.mark.parametrize("full", [False, True], ids=["scoped", "full"])
def test_workers_fills_its_command_and_is_carried_in_ticket_holder_and_record(
        full, lock_lines, build, write_config, seen):
    path, _tree, _made = build
    workers_config(write_config, workers=", workers = 3", lock_lines=lock_lines)
    tickets, holders = seen

    assert checking.check(ROUND, "B1", by="coder", full=full).passed

    [event] = ran(path)
    assert event["argv"][3:6] == ["-n", "3", "{memory_mib}"]
    assert len(event["argv"]) == (6 if full else 7)
    assert (tickets[0]["workers"], holders[0]["workers"], event["workers"]) == (3, 3, 3)


def test_an_undeclared_run_leaves_workers_as_written_and_records_none(
        build, write_config, seen):
    path, _tree, _made = build
    workers_config(write_config, workers="")
    tickets, holders = seen

    assert checking.check(ROUND, "B1", by="coder").passed

    [event] = ran(path)
    assert event["argv"][3:6] == ["-n", "{workers}", "{memory_mib}"]
    assert all("workers" not in one for one in [*tickets, *holders, event])
