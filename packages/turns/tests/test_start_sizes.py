"""The record of the last real start's sizes: written after a start on a thread of its own,
read by the start count for an entry that gives no preview."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import types

import pytest

import moxi_turns as turns
import start_targets
from moxi_dev.testing import PROC_WAIT_S, console_script
from moxi_turns import listeners, start_sizes, startcost
from moxi_turns.results import KeptText

#: What `print('p' * 40)` gives: its line end is two characters on Windows.
PRINTED = 40 + len(os.linesep)

MARK = "QUINCEWORD"


class Listed:
    def __init__(self, name, rows):
        self.name = name
        self._rows = rows

    def load(self):
        return types.SimpleNamespace(LISTENERS=self._rows)


@pytest.fixture(autouse=True)
def clear_targets(monkeypatch):
    start_targets.ANSWERS.clear()
    start_targets.CALLS.clear()
    # Each test sees its own first failure logged.
    monkeypatch.setattr(start_sizes, "_said_failed", False)


def _registry(order, *, limit=0, names=("alpha", "beta", "gamma", "raises", "slow")):
    entries = [Listed(name, [("start", f"start_targets:answer_{name}")])
               for name in names]
    return listeners.load(entries, order=order, limit=limit)


def _start(registry, *, off=(), wait_s=5.0, cwd=None, source="startup", harness="claude"):
    env = dict(os.environ)
    if off:
        env[listeners.START_TEXT_OFF_ENV] = json.dumps(list(off))
    event = turns.SessionEvent(event="start", harness=harness, session_id="s-1", env=env,
                               source=source, cwd=cwd)
    return listeners.ask(registry, event, wait_s)


def _seed(records):
    path = start_sizes.store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"harnesses": records}))
    return path


def _recorded(harness="claude"):
    assert start_sizes.wait_written(5.0)
    return start_sizes.read(harness)


def test_a_start_records_each_answering_entrys_sizes_and_keeps_a_failed_ones(tmp_path):
    old = {"chars": 77, "kept_chars": 7, "at": 1.0, "cwd": "/elsewhere"}
    _seed({"claude": {"raises": old, "slow": old, "gone": old}})
    program = console_script(tmp_path, "prog", "print('p' * 40)")
    start_targets.ANSWERS.update({"alpha": ["a" * 100, KeptText("k" * 30)],
                                  "beta": None, "gamma": "g" * 20, "slow": "late"})
    order = ("alpha", "beta", "gamma", "raises", "slow", f"run:{program}")
    began = time.time()
    text = _start(_registry(order), off=("gamma",), wait_s=0.5, cwd=str(tmp_path))
    assert text.startswith("k" * 30)
    found = _recorded()
    assert {name: (s.chars, s.kept_chars) for name, s in found.items()} == {
        "alpha": (130, 30), "beta": (0, 0), "gamma": (20, 0), "raises": (77, 7),
        "slow": (77, 7), f"run:{program}": (PRINTED, 0)}
    assert found["alpha"].cwd == str(tmp_path) and found["alpha"].at >= began
    assert found["raises"].at == 1.0              # its old record, untouched
    assert "gone" not in found                    # no longer on the list


def test_a_fork_start_records_nothing():
    start_targets.ANSWERS["alpha"] = "a" * 10
    _start(_registry(("alpha",)), source=listeners.FORK_SOURCE)
    assert _recorded() == {}
    assert not start_sizes.store_path().exists()


def test_the_count_takes_a_size_for_a_package_with_no_preview_and_a_program(
        tmp_path, monkeypatch, turns_env):
    from conftest import write_config
    from moxi import modules

    program = console_script(tmp_path, "prog", "print('p' * 40)")
    order = ["alpha", f"run:{program}"]
    write_config(turns_env, f"[start]\norder = {json.dumps(order)}\n")
    start_targets.ANSWERS["alpha"] = "a" * 300
    monkeypatch.setattr(modules, "extensions", lambda group, **_: (
        [Listed("alpha", [("start", "start_targets:answer_alpha")])]
        if group == listeners.GROUP else []))
    monkeypatch.setattr(modules, "present", lambda name: name == "alpha")
    started = _start(listeners.load(order=order, limit=0), cwd=str(tmp_path / "one"))
    assert start_sizes.wait_written(5.0)
    request = startcost.PreviewRequest("claude", str(tmp_path / "two"), env=dict(os.environ))
    cost = startcost.start_cost(startcost.start_parts(request))
    rows = {row.name: row for row in cost.rows}
    assert rows["alpha"].chars == 300 and rows[f"run:{program}"].chars == PRINTED
    assert cost.used_chars == len(started)
    recorded = start_sizes.read("claude")
    for name in order:
        assert rows[name].sized_at == recorded[name].at
        assert rows[name].sized_elsewhere is True
        assert rows[name].note == "the size of the last start"
    # The same folder is no other folder; another harness has no record.
    same = startcost.PreviewRequest("claude", str(tmp_path / "one"), env=dict(os.environ))
    assert not any(row.sized_elsewhere
                   for row in startcost.start_cost(startcost.start_parts(same)).rows)
    codex = startcost.PreviewRequest("codex", str(tmp_path / "one"), env=dict(os.environ))
    assert all(row.reason == startcost.NO_SIZE
               for row in startcost.start_cost(startcost.start_parts(codex)).rows)


def test_two_starts_at_once_leave_a_whole_file_with_each_entrys_later_record():
    path = start_sizes.store_path()
    listed = ("alpha", "beta", "gamma")
    gate = threading.Barrier(2)

    def write(records, at):
        gate.wait()
        start_sizes._write(path, "claude", f"/{at}", records, listed, at)

    late = threading.Thread(target=write, args=({"alpha": (2, 0), "beta": (2, 0)}, 200.0))
    early = threading.Thread(target=write, args=({"alpha": (1, 0), "gamma": (1, 0)}, 100.0))
    for t in (late, early):
        t.start()
    for t in (late, early):
        t.join(10)
    found = start_sizes.read("claude")
    assert {name: (s.chars, s.at) for name, s in found.items()} == {
        "alpha": (2, 200.0), "beta": (2, 200.0), "gamma": (1, 100.0)}
    json.loads(path.read_text())                   # whole


def test_two_processes_writing_at_once_leave_a_whole_file(tmp_path):
    script = tmp_path / "write.py"
    script.write_text(
        "import sys\n"
        "from moxi_turns import start_sizes\n"
        "name, at = sys.argv[1], float(sys.argv[2])\n"
        "for i in range(20):\n"
        "    start_sizes._write(start_sizes.store_path(), 'claude', None,\n"
        "                       {name: (i, 0)}, ('one', 'two'), at + i)\n")
    procs = [subprocess.Popen([sys.executable, "-P", str(script), name, at])
             for name, at in (("one", "1000"), ("two", "2000"))]
    for proc in procs:
        assert proc.wait(PROC_WAIT_S) == 0
    found = start_sizes.read("claude")
    assert {name: s.chars for name, s in found.items()} == {"one": 19, "two": 19}


@pytest.fixture
def held_lock(tmp_path):
    """turns' record lock, held by another process until the test ends."""
    path = start_sizes.store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    ready = tmp_path / "held"
    proc = subprocess.Popen([sys.executable, "-P", "-c", (
        "import sys, time\n"
        "from moxi import files\n"
        "with files.lock(sys.argv[1]):\n"
        "    open(sys.argv[2], 'w').close()\n"
        "    time.sleep(60)\n"), str(path.with_name(path.name + ".lock")), str(ready)])
    deadline = time.monotonic() + PROC_WAIT_S
    while not ready.exists() and time.monotonic() < deadline:
        time.sleep(0.02)
    assert ready.exists()
    yield path
    proc.kill()
    proc.wait(PROC_WAIT_S)


def test_a_held_lock_leaves_the_starts_text_and_time_as_they_are(held_lock, caplog):
    start_targets.ANSWERS.update({"alpha": "a" * 50, "beta": "b" * 20})
    # Only the two: a row off the list is asked too, and the slow one would be waited for.
    registry = _registry(("alpha", "beta"), names=("alpha", "beta"))
    began = time.monotonic()
    text = _start(registry)
    took = time.monotonic() - began
    assert text == "a" * 50 + "\n\n" + "b" * 20
    assert took < start_sizes.LOCK_WAIT_S
    assert start_sizes.wait_written(5.0)
    assert not held_lock.exists()
    said = [r for r in caplog.records if r.name == "moxi.turns.start_sizes"]
    assert len(said) == 1 and "could not record" in said[0].getMessage()
    _start(registry)                               # logged once per process
    assert start_sizes.wait_written(5.0)
    assert len([r for r in caplog.records if r.name == "moxi.turns.start_sizes"]) == 1


def test_an_unwritable_state_path_leaves_the_starts_text_as_it_is():
    path = start_sizes.store_path()
    path.parent.parent.mkdir(parents=True, exist_ok=True)
    if path.parent.exists():
        path.parent.rmdir()
    path.parent.write_text("a file where turns' state folder goes")
    start_targets.ANSWERS["alpha"] = "a" * 50
    assert _start(_registry(("alpha",))) == "a" * 50
    assert start_sizes.wait_written(5.0)
    assert start_sizes.read("claude") == {}


def test_a_write_whose_thread_cannot_start_leaves_nothing_to_wait_for(monkeypatch, caplog):
    def refuse(self):
        raise RuntimeError("can't start new thread")

    with monkeypatch.context() as patched:
        patched.setattr(threading.Thread, "start", refuse)
        assert start_sizes.record_later("claude", None, {"alpha": (5, 5)}, ["alpha"]) is None
    assert start_sizes.wait_written(0.0)
    said = [r for r in caplog.records if r.name == "moxi.turns.start_sizes"]
    assert len(said) == 1 and "could not record" in said[0].getMessage()
    # The next write goes as any other.
    assert start_sizes.record_later("claude", None, {"alpha": (5, 5)}, ["alpha"]) is not None
    assert _recorded()["alpha"].chars == 5


def test_a_wait_while_a_write_is_being_started_waits_for_it(monkeypatch):
    real, waits, starting = threading.Thread.start, [], threading.Event()

    def start(self):
        if self.name == "turns-start-sizes":
            starting.set()
            time.sleep(0.2)              # the waiter below asks in this gap
        real(self)

    def wait():
        starting.wait(5.0)
        try:
            waits.append(start_sizes.wait_written(5.0))
        except RuntimeError as exc:
            waits.append(exc)

    waiter = threading.Thread(target=wait, name="waiter")
    waiter.start()
    monkeypatch.setattr(threading.Thread, "start", start)
    start_sizes.record_later("claude", None, {"alpha": (5, 5)}, ["alpha"])
    waiter.join(10.0)
    assert waits == [True]
    assert start_sizes.read("claude")["alpha"].chars == 5


def test_the_record_holds_no_word_of_any_text():
    start_targets.ANSWERS.update({"alpha": [f"{MARK} plain", KeptText(f"{MARK} kept")],
                                  "beta": MARK * 500})
    _start(_registry(("alpha", "beta"), limit=200))
    assert start_sizes.wait_written(5.0)
    data = start_sizes.store_path().read_text()
    assert MARK not in data and set(json.loads(data)["harnesses"]["claude"]) == {"alpha",
                                                                              "beta"}


@pytest.mark.parametrize("held", [
    "not json", "[]", '{"harnesses": []}', '{"harnesses": {"claude": {"a": {"chars": -1, '
    '"kept_chars": 0, "at": 1, "cwd": null}}}}', '{"harnesses": {"claude": {"a": {"chars": '
    '1, "kept_chars": 2, "at": 1, "cwd": null}}}}'])
def test_a_record_of_another_shape_reads_as_none_and_a_start_replaces_it(held):
    path = start_sizes.store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(held)
    assert start_sizes.read("claude") == {}
    start_targets.ANSWERS["alpha"] = "a" * 5
    _start(_registry(("alpha",)))
    assert {name: s.chars for name, s in _recorded().items()} == {"alpha": 5}
