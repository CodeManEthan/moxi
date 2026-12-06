"""The lander's local run (`queue_ci.QueueCi.local`) through the machine's check lock: its
ticket goes ahead of checks that asked first, it waits for a place like any run, it is
admitted beside a running check by `ci.local`'s own `memory_mib`, and it runs tagged,
named in its holder record and ended whole. Every lock is in the test's own state
folder; the memory reading is injected."""

from __future__ import annotations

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

from moxi_rounds import check_line, checking, ci, queue_ci

PY = sys.executable
VALUES = {"round": "queue/proj-a", "stage": "b7", "repo": "proj-a"}


def local_ci(tmp_path: Path, code: str, *, memory_mib: int | None = None,
             at_once: int = 1, say=None) -> queue_ci.QueueCi:
    """A `QueueCi` whose `ci.local` runs a script holding `code`, saying its lines to
    `say`."""
    script = tmp_path / "local.py"
    script.write_text(code, encoding="utf-8")
    found = ci.Declared(workflows=(), local=(PY, str(script)), local_timeout_s=60,
                        remote=None, status=(), ids=(), status_timeout_s=1,
                        local_memory_mib=memory_mib)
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
    assert done.held == {"check_lock": 2, "available_mib": 300, "need_mib": 250}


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
    assert done[0].held == {"check_lock": 2, "available_mib": 12000, "need_mib": 10240}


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
