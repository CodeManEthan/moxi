"""The lander's local run (`queue_ci.QueueCi.local`) through the machine's check lock: its
ticket goes ahead of checks that asked first, it waits for a place like any run, it is
admitted beside a running check by `ci.local`'s own `memory_mib`, it carries the test
workers `ci.local` declares into its ticket, holder record and place, and it runs tagged,
named in its holder record and ended whole. Every lock is in the test's own state
folder; the memory reading is injected."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi import config, proc
from moxi_dev.testing import PROC_WAIT_S, wait_for
from test_check_run_ends import POSIX, command, ident, leftover, signalled
from test_check_slots import hold
from test_lane_check import free_when

from moxi_rounds import batching, check_line, check_temp, checking, ci, queue_ci
from moxi_rounds.errors import RoundsError

PY = sys.executable
VALUES = {"round": "queue/proj-a", "stage": "b7", "repo": "proj-a"}


def local_ci(tmp_path: Path, code: str, *, memory_mib: int | None = None,
             workers: int | None = None, alone: bool = False, at_once: int = 1,
             say=None) -> queue_ci.QueueCi:
    """A `QueueCi` whose `ci.local` runs a script holding `code`, saying its lines to
    `say`."""
    script = tmp_path / "local.py"
    script.write_text(code, encoding="utf-8")
    found = ci.Declared(workflows=(), local=(PY, str(script)), local_timeout_s=60,
                        remote=None, status=(), ids=(), status_timeout_s=1,
                        local_memory_mib=memory_mib, local_workers=workers,
                        local_alone=alone)
    return queue_ci.QueueCi(found, local_log=tmp_path / "local.log", at_once=at_once,
                            say=say)


@pytest.fixture(params=[0.0, 2.0], ids=["step-now", "step-slow"])
def before_wait_s(request, monkeypatch):
    """How long the local run's steps before its wait for a place take: a slow step
    stands in for a loaded machine."""
    if request.param:
        real = checking.fill

        def slow(*args, **kwargs):
            time.sleep(request.param)
            return real(*args, **kwargs)
        monkeypatch.setattr(checking, "fill", slow)
    return request.param


def test_the_local_run_goes_ahead_of_tickets_that_came_first_and_waits_for_a_place(
        fenced, holder, tmp_path, before_wait_s):
    lock = checking.lock_file()
    held = holder(lock)
    earlier = check_line.take(lock, {**check_line.me(), "round": "proj-a/earlier",
                                     "stage": "B1", "step": "check"})
    said: list[str] = []
    say = free_when(held, "waiting for the machine's check lock", said)

    done = local_ci(tmp_path, "print('local ran')", say=say).local(tmp_path, VALUES)

    assert done.exit_code == 0 and done.held == {"check_lock": 1}
    assert said[0] == (f"waiting for the machine's check lock, held by pid {held.own_pid}; "
                       "0 ahead of you")
    assert said[1].startswith("got the check lock after ")
    assert [one.path for one in check_line.tickets(lock)] == [earlier]
    assert not check_line.holder_file(lock).exists()


def test_a_waiting_local_run_calls_a_new_alert_at_each_poll(fenced, holder, tmp_path):
    lock = checking.lock_file()
    held = holder(lock)
    made: list[list] = []

    def new_alert():
        polls: list = []
        made.append(polls)
        return polls.append

    found = local_ci(tmp_path, "pass")
    found.new_alert = new_alert
    threading.Timer(1.0, held.stdin.close).start()

    done = found.local(tmp_path, VALUES)

    assert done.exit_code == 0
    [polls] = made
    assert polls and all(one.parent == check_line.line_dir(lock) for one in polls)


def test_the_local_run_is_admitted_beside_a_check_by_its_own_memory_mib(
        fenced, holder, tmp_path, monkeypatch):
    hold(holder, 1, memory_mib=100)
    monkeypatch.setattr(check_line, "available_mib", lambda: 300)

    done = local_ci(tmp_path, "pass", memory_mib=150, at_once=2).local(tmp_path, VALUES)

    assert done.exit_code == 0
    assert done.held == {"check_lock": 2, "available_mib": 300, "need_mib": 250,
                         "places_held": 1}


def test_the_local_run_carries_its_workers_into_its_ticket_holder_and_place(
        fenced, tmp_path, monkeypatch):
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

    done = local_ci(tmp_path, "pass", workers=4).local(tmp_path, VALUES)

    assert done.exit_code == 0 and done.held == {"check_lock": 1, "workers": 4}
    assert tickets[0]["workers"] == 4 and holders[0]["workers"] == 4
    # The lander copies every field the place names into the check.ran it writes.
    assert {key: done.held[key] for key in batching.LOCK_FIELDS if key in done.held} == (
        done.held)


def recorded(monkeypatch) -> tuple[list[dict], list[dict]]:
    """The fields of every ticket taken and every holder record written from here on."""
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


def test_a_local_run_that_must_run_alone_says_so_and_names_its_place_as_its_root(
        fenced, tmp_path, monkeypatch):
    tickets, holders = recorded(monkeypatch)
    place = tmp_path / "place"
    place.mkdir()

    done = local_ci(tmp_path, "pass", alone=True).local(place, VALUES)

    assert done.exit_code == 0
    assert (tickets[0]["alone"], tickets[0]["cwd"]) == (True, str(place))
    assert (holders[0]["alone"], holders[0]["cwd"]) == (True, str(place))


def test_a_local_run_that_must_run_alone_waits_until_no_place_is_held(
        fenced, holder, tmp_path, monkeypatch, before_wait_s):
    held = hold(holder, 1, memory_mib=100)
    monkeypatch.setattr(check_line, "available_mib", lambda: 1_000_000)
    said: list[str] = []
    say = free_when(held, "check lock 2 of 2 is free", said)

    done = local_ci(tmp_path, "pass", memory_mib=100, alone=True, at_once=2,
                    say=say).local(tmp_path, VALUES)

    assert done.held["check_lock"] == 1
    assert said[0] == ("check lock 2 of 2 is free; waiting: this check runs alone, so it "
                       "starts once no place is held")


def lock_config(write_config, need_mib: int) -> None:
    """Write rounds' config: two places and `need_mib`; its modification time moved on,
    so a file system whose clock is coarse still shows a rewrite."""
    import os

    path = write_config(f"[check_lock]\nat_once = 2\nneed_mib = {need_mib}\n")
    found = path.stat()
    os.utime(path, ns=(found.st_atime_ns, found.st_mtime_ns + 1_000_000_000))


def test_a_landers_local_run_reads_a_lowered_need_while_it_waits(
        fenced, holder, tmp_path, monkeypatch, write_config):
    from moxi_rounds import settings

    monkeypatch.setattr(check_line, "LINE_POLL_S", 0.02)
    monkeypatch.setattr(check_line, "available_mib", lambda: 12000)
    lock_config(write_config, 14592)
    other = hold(holder, 1, memory_mib=7168)
    said: list[str] = []
    queue = local_ci(tmp_path, "pass", memory_mib=7168, say=said.append)
    queue.limits = checking.LockLimits(settings.load())
    done: list = []
    runner = threading.Thread(target=lambda: done.append(queue.local(tmp_path, VALUES)),
                              daemon=True)
    runner.start()
    try:
        wait_for(lambda: said, PROC_WAIT_S, what="the waiting line")
        assert "a second check needs 14.2G" in said[0]

        lock_config(write_config, 10240)
        runner.join(PROC_WAIT_S)
    finally:
        other.stdin.close()

    assert done and done[0].exit_code == 0
    assert done[0].held == {"check_lock": 2, "available_mib": 12000, "need_mib": 10240,
                            "places_held": 1}


def test_a_local_run_with_no_memory_mib_waits_until_it_would_be_alone(
        fenced, holder, tmp_path, monkeypatch, before_wait_s):
    held = hold(holder, 1, memory_mib=100)
    monkeypatch.setattr(check_line, "available_mib", lambda: 1_000_000)
    said: list[str] = []
    say = free_when(held, "check lock 2 of 2 is free", said)

    done = local_ci(tmp_path, "pass", at_once=2, say=say).local(tmp_path, VALUES)

    assert done.held == {"check_lock": 1}
    assert said[0] == ("check lock 2 of 2 is free, but this check declares no memory_mib, "
                       "so it runs only alone")
    assert said[-1].startswith("got check lock 1 of 2 after ") and said[-1].endswith(
        ", alone")


@POSIX
def test_the_local_run_is_tagged_named_and_ended_whole(fenced, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    holder_file = check_line.holder_file(checking.lock_file())
    code = command(out, setsid=True, then=f"""
import json
record = json.loads(pathlib.Path({str(holder_file)!r}).read_text(encoding="utf-8"))
(out / "record").write_text(json.dumps(record))
""")

    done = local_ci(tmp_path, code).local(tmp_path, VALUES)

    assert done.exit_code == 0
    left = leftover(out)
    record = leftover(out, "record")
    assert record["run_tag"] == left["tag"]
    assert (record["round"], record["stage"], record["step"], record["repo"]) == (
        "queue/proj-a", "b7", ci.LOCAL, "proj-a")
    assert record["run_pid"] == int((out / "first").read_text())
    assert record["output"] == str(tmp_path / "local.log")
    assert signalled(out) == {"signal": "SIGTERM", "held": True}
    assert not proc.alive(ident(left)) and not holder_file.exists()


def test_the_local_run_fills_base(fenced, tmp_path):
    script = tmp_path / "local.py"
    script.write_text("import sys\nprint(sys.argv[-1])\n", encoding="utf-8")
    found = ci.Declared(workflows=(), local=(PY, str(script), "base-{base}"),
                        local_timeout_s=30, remote=None, status=(), ids=(),
                        status_timeout_s=1)
    done = queue_ci.QueueCi(found, local_log=tmp_path / "local.log").local(
        tmp_path, {**VALUES, "base": "abc123"})

    assert done is not None and done.exit_code == 0
    assert done.argv == (PY, str(script), "base-abc123")


def test_the_local_run_has_a_temp_dir_of_its_own_gone_once_it_passes(
        fenced, tmp_path, own_check_temp):
    code = """import os, pathlib, sys
root = pathlib.Path(os.environ["PYTEST_DEBUG_TEMPROOT"])
(root / "left").write_text("x")
print(root)
"""
    done = local_ci(tmp_path, code).local(tmp_path, VALUES)

    assert done.exit_code == 0
    root = Path((tmp_path / "local.log").read_text(encoding="utf-8").strip())
    assert root.parent == Path(os.path.realpath(own_check_temp))
    assert root.name.startswith(check_temp.DIR_PREFIX)
    assert list(own_check_temp.glob(f"{check_temp.DIR_PREFIX}*")) == []


def test_a_local_run_that_fails_keeps_its_temp_dir(fenced, tmp_path, own_check_temp):
    code = """import os, pathlib
pathlib.Path(os.environ["PYTEST_DEBUG_TEMPROOT"], "left").write_text("x")
raise SystemExit(4)
"""
    done = local_ci(tmp_path, code).local(tmp_path, VALUES)

    assert (done.exit_code, done.ended) == (4, "exit")
    [kept] = own_check_temp.glob(f"{check_temp.DIR_PREFIX}*.kept")
    record = json.loads(kept.read_text(encoding="utf-8"))
    assert record["output"] == str(tmp_path / "local.log")
    assert (kept.with_suffix("") / "left").exists()


def test_a_local_run_with_no_place_for_a_temp_dir_could_not_start(
        fenced, tmp_path, monkeypatch):
    def refuse(env):
        raise RoundsError("no place", "set TMPDIR")

    monkeypatch.setattr(check_temp, "place", refuse)
    done = local_ci(tmp_path, "raise SystemExit('ran')").local(tmp_path, VALUES)

    assert (done.exit_code, done.ended) == (127, "could not start")
    assert "no place; set TMPDIR" in Path(done.output).read_text(encoding="utf-8")


def test_the_local_run_passes_its_memory_cap_and_records_the_figure(
        fenced, tmp_path, monkeypatch):
    plan = SimpleNamespace(cap=proc.Cap(150), backend="stand-in")
    called = {}

    def run(argv, **options):
        called.update(argv=argv, **options)
        options["on_start"](proc.identity(os.getpid()))
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(checking, "check_cap", lambda memory_mib, env=None: plan)
    monkeypatch.setattr(proc, "run", run)

    done = local_ci(tmp_path, "pass", memory_mib=150).local(tmp_path, VALUES)

    assert done.exit_code == 0 and done.held["cap_mib"] == 150
    assert called["cap"] is plan and called["end_leftovers"] is True
    assert called["timeout_s"] == 60 and called["cwd"] == tmp_path


def test_a_cap_refusal_runs_nothing_and_takes_no_lock(fenced, tmp_path, monkeypatch):
    def refuse(memory_mib, *, env=None):
        raise proc.CapError("no cap backend")

    monkeypatch.setattr(checking, "check_cap", refuse)
    done = local_ci(tmp_path, "raise SystemExit('ran')", memory_mib=150).local(
        tmp_path, VALUES)

    assert done.exit_code == 127 and done.held == {}
    assert "no cap backend" in Path(done.output).read_text(encoding="utf-8")
    assert not checking.lock_file().parent.exists() or check_line.tickets(
        checking.lock_file()) == []


def test_a_core_config_a_cap_cant_be_read_from_runs_nothing_and_takes_no_lock(
        fenced, tmp_path, monkeypatch):
    def unreadable(memory_mib, *, env=None):
        raise config.ConfigError("moxi.toml", "memory_cap.checks", "is not true or false",
                                 "set it to true or false")

    monkeypatch.setattr(checking, "check_cap", unreadable)
    done = local_ci(tmp_path, "raise SystemExit('ran')", memory_mib=150).local(
        tmp_path, VALUES)

    assert done.exit_code == 127 and done.held == {}
    assert "is not true or false" in Path(done.output).read_text(encoding="utf-8")
    assert not checking.lock_file().parent.exists() or check_line.tickets(
        checking.lock_file()) == []


def test_a_core_cap_figure_the_local_run_does_not_read_leaves_it_running(
        fenced, tmp_path):
    config.set_value("moxi", "memory_cap.static_max_mib", -2, by="test")

    done = local_ci(tmp_path, "pass", memory_mib=150).local(tmp_path, VALUES)

    assert done.exit_code == 0 and "cap_mib" not in done.held


def test_a_local_of_none_takes_no_place(fenced, tmp_path):
    found = ci.Declared(workflows=(), local=None, local_timeout_s=None, remote=None,
                        status=(), ids=(), status_timeout_s=1)
    queue = queue_ci.QueueCi(found, local_log=tmp_path / "local.log")

    assert queue.local(tmp_path, VALUES) is None
    assert not checking.lock_file().parent.exists() or check_line.tickets(
        checking.lock_file()) == []


def retest_ci(tmp_path: Path, command: tuple[str, ...], *, memory_mib: int | None = None,
              workers: int | None = None, limits=None) -> queue_ci.QueueCi:
    found = ci.Declared(
        workflows=(), local=None, local_timeout_s=None, remote=None, status=(), ids=(),
        status_timeout_s=1,
        retest=ci.Retest(command, timeout_s=30, memory_mib=memory_mib,
                         jobs=("scoped",), workers=workers))
    return queue_ci.QueueCi(found, local_log=tmp_path / "local.log", limits=limits)


def test_a_retest_expands_ids_runs_from_the_named_dir_and_holds_the_check_line(
        fenced, tmp_path):
    script = tmp_path / "retest.py"
    script.write_text("""import json, pathlib, sys
pathlib.Path(sys.argv[1]).write_text('<testsuite />', encoding='utf-8')
pathlib.Path(sys.argv[2]).write_text(json.dumps({
    'cwd': str(pathlib.Path.cwd()), 'argv': sys.argv[3:]}), encoding='utf-8')
""", encoding="utf-8")
    run_dir = tmp_path / "package"
    run_dir.mkdir()
    record = tmp_path / "record.json"
    report = tmp_path / "report.xml"
    report.write_text("old", encoding="utf-8")
    queue = retest_ci(tmp_path, (PY, str(script), "{report}", str(record), "{tests}",
                                 "job-{job}", "dir-{dir}", "root-{root}"),
                            memory_mib=512)
    values = {**VALUES, "tests": ["tests/test_a.py::test_one",
                                   "tests/test_b.py::test_two"],
              "job": "scoped", "dir": "package", "root": str(tmp_path)}

    done = queue.retest(run_dir, values, report)

    assert done.ended == "exit" and done.exit_code == 0
    assert done.held == {"check_lock": 1}
    assert done.argv[-5:] == ("tests/test_a.py::test_one", "tests/test_b.py::test_two",
                              "job-scoped", "dir-package", f"root-{tmp_path}")
    written = json.loads(record.read_text(encoding="utf-8"))
    assert written == {"cwd": str(run_dir), "argv": list(done.argv[4:])}
    assert report.read_text(encoding="utf-8") == "<testsuite />"


def test_a_retest_waits_first_in_line_for_the_check_line(fenced, holder, tmp_path):
    lock = checking.lock_file()
    held = holder(lock)
    earlier = check_line.take(lock, {**check_line.me(), "round": "proj-a/earlier",
                                     "stage": "B1", "step": "check"})
    threading.Timer(1.0, held.stdin.close).start()
    command = (PY, "-c", "import pathlib,sys; pathlib.Path(sys.argv[1]).write_text("
               "'<testsuite />', encoding='utf-8')", "{report}", "{tests}")
    queue = retest_ci(tmp_path, command)
    report = tmp_path / "report.xml"

    done = queue.retest(tmp_path, {**VALUES,
                                   "tests": ["tests/test_a.py::test_one"],
                                   "job": "scoped", "dir": ".",
                                   "root": str(tmp_path)}, report)

    assert done.ended == "exit" and done.held == {"check_lock": 1}
    assert report.read_text(encoding="utf-8") == "<testsuite />"
    assert [one.path for one in check_line.tickets(lock)] == [earlier]


def test_a_retest_given_wait_s_stops_waiting_for_a_held_line_there(
        fenced, holder, tmp_path):
    lock = checking.lock_file()
    held = holder(lock)
    queue = retest_ci(tmp_path, (PY, "-c", "pass", "{report}", "{tests}"))
    release = threading.Timer(20.0, held.stdin.close)
    release.start()
    began = time.monotonic()

    try:
        with pytest.raises(check_line.NotFree) as caught:
            queue.retest(tmp_path, {**VALUES, "tests": ["tests/test_a.py::test_one"],
                                    "job": "scoped", "dir": ".", "root": str(tmp_path)},
                         tmp_path / "report.xml", wait_s=0.5)
    finally:
        release.cancel()
        held.stdin.close()

    assert caught.value.timed_out and 0.5 <= time.monotonic() - began < 20
    assert check_line.tickets(lock) == []


def test_a_retest_records_time_signal_and_start_ends_even_when_a_report_was_left(
        fenced, tmp_path, monkeypatch):
    report = tmp_path / "report.xml"
    values = {**VALUES, "tests": ["tests/test_a.py::test_one"], "job": "scoped",
              "dir": ".", "root": str(tmp_path)}
    queue = retest_ci(tmp_path, ("runner", "{tests}", "{report}"))

    def timed_out(*_args, **_kwargs):
        report.write_text("<testsuite />", encoding="utf-8")
        raise subprocess.TimeoutExpired("runner", 30)

    monkeypatch.setattr(queue_ci.proc, "run", timed_out)
    timed = queue.retest(tmp_path, values, report)
    assert timed.ended == "time" and timed.exit_code is None and report.exists()

    monkeypatch.setattr(queue_ci.proc, "run", lambda *_args, **_kwargs:
                        subprocess.CompletedProcess([], -9))
    signalled = queue.retest(tmp_path, values, report)
    assert signalled.ended == "signal" and signalled.exit_code == -9

    def memory_end(*_args, **kwargs):
        Path(kwargs["output"]).write_text("runner: ended for memory\n", encoding="utf-8")
        return subprocess.CompletedProcess([], -9)

    monkeypatch.setattr(queue_ci.proc, "run", memory_end)
    memory = queue.retest(tmp_path, values, report)
    assert memory.ended == "memory" and memory.exit_code == -9

    def could_not_start(*_args, **_kwargs):
        raise OSError("missing")

    monkeypatch.setattr(queue_ci.proc, "run", could_not_start)
    missing = queue.retest(tmp_path, values, report)
    assert missing.ended == "could not start" and missing.exit_code == 127


@pytest.mark.parametrize("workers", [1, None], ids=["one-worker", "left-out"])
def test_a_retest_starts_beside_a_check_by_the_workers_it_declares(
        fenced, holder, tmp_path, monkeypatch, workers):
    """Beside a check that uses 8 of 16 test workers. One that declares none counts as
    every CPU and waits."""
    lock = checking.lock_file()
    held = hold(holder, 1, memory_mib=100)
    record = check_line.holder_file(lock)
    fields = json.loads(record.read_text(encoding="utf-8"))
    check_line.write_holder(lock, {**fields, "workers": 8})
    monkeypatch.setattr(check_line, "cpu_count", lambda: 16)
    monkeypatch.setattr(check_line, "available_mib", lambda: 100_000)
    queue = retest_ci(
        tmp_path, (PY, "-c", "pass", "{report}", "{tests}"), memory_mib=100,
        workers=workers,
        limits=lambda: check_line.Limits(at_once=2, need_mib=200, workers_max=16))
    values = {**VALUES, "tests": ["tests/test_a.py::test_one"], "job": "scoped",
              "dir": ".", "root": str(tmp_path)}

    if workers is None:
        with pytest.raises(check_line.NotFree) as caught:
            queue.retest(tmp_path, values, tmp_path / "report.xml", wait_s=0.5)
        assert caught.value.timed_out and "test workers" in caught.value.words
    else:
        done = queue.retest(tmp_path, values, tmp_path / "report.xml", wait_s=0.0)
        assert done.ended == "exit"
        assert (done.held["check_lock"], done.held["workers"]) == (2, 1)
    assert held.poll() is None
