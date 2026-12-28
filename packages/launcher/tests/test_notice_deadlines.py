"""A stalled notice and recovery across processes, with the teller's own keyed record."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import files
from moxi_dev.testing import wait_for
from moxi_launcher import queue, queue_store, store, tick, watch

from test_tick import Launcher, Usage, add, end_row, find, write_rotation
from test_watch import NOW, at, every_minute, write_runs

teller = pytest.importorskip("moxi_comms.teller")

WAIT_S = 20
SHORT_TIMEOUT_S = 6
WATCH_KEY = (watch.STOP_KEY, watch.NO_TICK, at(20))


class Wire:
    """Run the real teller with the transport and recipient reads local to the test."""

    def __init__(self, work_dir, patch, mode="send"):
        self.work_dir = work_dir
        self.mode = mode
        patch(teller, "_recipients", lambda head: ("", head["named"] or ["lead"]))
        patch(teller, "_send_as", self.post)

    def post(self, module, name, to, text, **options):
        if self.mode == "race":
            self.signal()
            wait_for((self.work_dir / "release").exists, timeout=WAIT_S)
        with (self.work_dir / "posts.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"to": to, "text": text}) + "\n")
        return SimpleNamespace(outcome="sent", message_id=1)

    def signal(self):
        (self.work_dir / "entered").touch()

    def hang(self):
        self.signal()
        threading.Event().wait()

    def tell(self, *args, **kwargs):
        if self.mode == "hang":
            self.hang()
        return teller.tell(*args, **kwargs)

    retry_told = staticmethod(teller.retry_told)
    told_records = staticmethod(teller.told_records)


def queue_tick(wire):
    return tick.tick(room_api=Usage(), launch=Launcher(), teller=wire, rounds_api=None,
                     check_api=None, result_api=None, drive_api=None)


def watch_pass(wire, *, dry_run=False):
    return watch.run(now=NOW, comms=watch.Comms(wire, watch.OWNER_INTERFACE),
                     rounds_api=None, usage=None, cache=None, dry_run=dry_run)


def run_child(work_dir, act, mode, request_id):
    tick.NOTICE_TIMEOUT_S = watch.PASS_TIMEOUT_S = SHORT_TIMEOUT_S
    tick._settings = lambda: {"queue.enabled": True}
    wire = Wire(work_dir, setattr, mode)
    if act in ("watch", "dry"):
        if act == "dry":
            wire.mode = "send"
            teller._check_as = lambda *args, **options: wire.hang()
        elif mode == "record":
            watch._write_record = lambda *args: wire.hang()
        watch_pass(wire, dry_run=act == "dry")
    elif act == "waiter":
        conn = store.connect()
        try:
            tick.on_run_end(conn, request_id, {"status": 1}, lock=tick.lock_path(),
                            room_api=Usage(), teller=wire, result_api=None)
        finally:
            conn.close()
    else:
        queue_tick(wire)


@contextmanager
def child(work_dir, act, mode, request_id=""):
    with subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), str(work_dir), act, mode,
             request_id], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as run:
        try:
            wait_for(lambda: (work_dir / "entered").exists() or run.poll() is not None,
                     timeout=WAIT_S)
            if run.poll() is not None:
                pytest.fail(f"sender exited before the test's checkpoint: {run.communicate()}")
            yield run
        finally:
            if run.poll() is None:
                run.kill()
            run.communicate(timeout=WAIT_S)


def sent_once(work_dir, key):
    [kept] = teller.told_records("launcher", key=key)
    [send] = kept.sends
    assert kept.state == send.state == "sent"
    assert send.message_id == 1
    posts = (work_dir / "posts.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(line) for line in posts] == [{"to": ["lead"], "text": kept.text}]


@pytest.fixture
def queued(tmp_path, monkeypatch):
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True})
    write_rotation(("a1", "claude", 2))
    brief = tmp_path / "job.md"
    brief.write_text("Do the work.\n")
    add(brief, tmp_path, "--id", "first", "--notify", "lead")
    queue_tick(None)
    job = find("first")
    assert job.state == "running"
    end_row(job.request_id, 1)
    return brief, job


def notice_of(seq):
    conn = store.connect()
    try:
        [event] = [e for e in queue_store.events(conn, seq) if e.kind == "notice"]
        return event
    finally:
        conn.close()


@pytest.mark.parametrize("act", ["tick", "waiter"])
def test_a_stalled_sender_releases_the_queue_and_dies_at_its_deadline(
        queued, tmp_path, monkeypatch, act):
    brief, job = queued
    wire = Wire(tmp_path, monkeypatch.setattr)
    with child(tmp_path, act, "hang", job.request_id) as run:
        assert find("first").state == "failed"
        event = notice_of(job.seq)
        assert event.told is None
        if act == "tick":
            assert tick.read_stamp()["outcome"] == "ticked"
        with files.lock(tick.lock_path(), timeout_s=0):
            pass
        add(brief, tmp_path, "--id", "next")
        second = queue_tick(wire)
        assert second.data["told"] == 1
        assert find("next").state == "running" and run.poll() is None
        _, err = run.communicate(timeout=WAIT_S)
        assert run.returncode == 0 and "notices exceeded" in err
    sent_once(tmp_path, tick.teller_key(event))


def test_concurrent_ticks_share_the_tellers_key_and_keep_the_newer_stamp(
        queued, tmp_path, monkeypatch):
    _, job = queued
    wire = Wire(tmp_path, monkeypatch.setattr)
    with child(tmp_path, "tick", "race") as run:
        event = notice_of(job.seq)
        key = tick.teller_key(event)
        assert queue_tick(wire).data["told"] == 1
        assert notice_of(job.seq).told["state"] == "trying"
        newest = tick.read_stamp()
        (tmp_path / "release").touch()
        _, err = run.communicate(timeout=WAIT_S)
        assert run.returncode == 0 and not err
    assert notice_of(job.seq).told["state"] == "sent"
    assert tick.read_stamp() == newest
    sent_once(tmp_path, key)


@pytest.mark.parametrize(("act", "mode"), [
    ("watch", "hang"), ("dry", "hang"), ("watch", "record"),
])
def test_a_stalled_watch_exits_and_the_next_pass_tells_the_key_once(
        tmp_path, monkeypatch, act, mode):
    write_runs(*every_minute(60, 20))
    wire = Wire(tmp_path, monkeypatch.setattr)
    with child(tmp_path, act, mode) as run:
        if act == "dry":
            with files.lock(watch.lock_path(), timeout_s=0):
                pass
        else:
            with pytest.raises(files.LockTimeout):
                with files.lock(watch.lock_path(), timeout_s=0):
                    pytest.fail("the watch released its lock before the checkpoint")
        assert not watch.path().exists()
        _, err = run.communicate(timeout=WAIT_S)
        assert run.returncode == 1 and "moxi-launcher-watch exceeded" in err
    with files.lock(watch.lock_path(), timeout_s=0):
        pass
    assert watch_pass(wire).stop.told
    assert watch.read_record().stop.key == WATCH_KEY
    assert watch_pass(wire).told == ()
    sent_once(tmp_path, WATCH_KEY)


if __name__ == "__main__":
    run_child(Path(sys.argv[1]), *sys.argv[2:])
