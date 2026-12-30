"""Whose fault it is, by act: a fault is a job's own only when another job finished the
same act in the streak, and a job finishes an act only where the code says so. For each
act of `tick.ACTS`, one row: the act breaks for every job that does it (the pass's: after
three ticks nobody is put aside or told, and the stamp counts three failed passes), and
it breaks for one job beside another that finishes it (that job is put aside or told at
the third pass)."""

from __future__ import annotations

import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from moxi_launcher import forkbase, queue, queue_store, queued_check, store, tick

from test_tick import Launcher, add, end_row, find, write_rotation
from test_tick_faults import (BrokenAdapter, assert_the_passes, brief, gate_holds,  # noqa: F401
                              notices_of, quiet, raise_for, raise_holds, ticked, usage)

#: What `_keep_fault` writes at a job's third fault with another job through its act.
TOLD = "passes in a row"


@dataclass
class Row:
    """One act's case: its name as the tick gives it, the jobs it breaks for, and one
    tick of it (by the pass's number)."""

    name: str
    bad: tuple[str, ...]
    tick: Callable[[int], object]


def jobs(brief, tmp_path, *job_ids: str, rotation=(("a1", "claude", 2),),
         harness: str | None = None) -> None:
    write_rotation(*rotation)
    for job_id in job_ids:
        add(brief, tmp_path, "--id", job_id, "--notify", f"lead-{job_id}",
            *(("--harness", harness) if harness else ()))


def plain(usage) -> Callable[[int], object]:
    return lambda n: ticked(usage)


def settings_of(job_id: str, **changes) -> None:
    conn = store.connect()
    try:
        job = queue_store.find(conn, job_id)
        queue_store.update(conn, job.seq, settings={**job.settings, **changes})
    finally:
        conn.close()


def bad_of(case: str, *, one: tuple[str, ...] = ("d1",)) -> tuple[str, ...]:
    return ("d1", "d2") if case == "all" else one


def broken(monkeypatch, owner, name: str, bad, job_of, good=None,
           words="it broke") -> None:
    """`owner.name` raises for the jobs `job_of(*args)` names in `bad`, and runs `good`
    (the real one when None) for the rest."""
    real = getattr(owner, name)

    def call(*args, **kwargs):
        if job_of(*args) in bad:
            raise RuntimeError(words)
        return (good or real)(*args, **kwargs)

    monkeypatch.setattr(owner, name, call)


def running(usage, brief, tmp_path, *job_ids: str) -> None:
    jobs(brief, tmp_path, *job_ids)
    ticked(usage)
    assert all(find(j).state == "running" for j in job_ids)


def row_reap(case, usage, brief, tmp_path, monkeypatch):
    running(usage, brief, tmp_path, "d1", "d2")
    bad = bad_of(case)
    ids = {find(j).request_id: j for j in ("d1", "d2")}
    broken(monkeypatch, tick, "end_of", bad, lambda conn, row: ids.get(row.request_id))
    return Row("reap", bad, plain(usage))


def row_settle(case, usage, brief, tmp_path, monkeypatch):
    running(usage, brief, tmp_path, "d1", "d2")
    for job_id in ("d1", "d2"):
        end_row(find(job_id).request_id)
    bad = bad_of(case)
    broken(monkeypatch, tick, "settle", bad, lambda conn, job, *a, **k: job.job_id)
    return Row("settle", bad, plain(usage))


def row_check(case, usage, brief, tmp_path, monkeypatch):
    jobs(brief, tmp_path, "d1", "d2")
    bad = bad_of(case)

    def owed(conn):
        return [queue_store.find(conn, j) for j in ("d1", "d2")]

    def follow(conn, job, api, *, at, on_written):
        on_written()

    monkeypatch.setattr(queue_store, "owed_checks", owed)
    monkeypatch.setattr(queued_check, "rounds_api", lambda: None)
    monkeypatch.setattr(queued_check, "follow", follow)
    broken(monkeypatch, queued_check, "follow", bad, lambda conn, job, *a, **k: job.job_id)
    return Row("check", bad, plain(usage))


def row_holds(case, usage, brief, tmp_path, monkeypatch):
    jobs(brief, tmp_path, "d1", "d2")
    bad = bad_of(case)
    raise_holds(monkeypatch, set(bad))
    return Row("holds", bad, plain(usage))


def lost(job_id: str) -> None:
    """`job_id` waits again after a last run that was lost, its launch row still there."""
    conn = store.connect()
    try:
        store.insert(conn, request_id=f"old-{job_id}", by="test", harness="command",
                     target="headless", cwd=".", values={}, argv=["x"], env={},
                     posture="")
        job = queue_store.find(conn, job_id)
        queue_store.update(conn, job.seq, state="waiting", runs=[
            {"n": 1, "request_id": f"old-{job_id}", "end": {"outcome": "lost"}}])
    finally:
        conn.close()


def no_place(job_id: str) -> None:
    """`job_id` sets no `--cwd`, so it holds no place before the walk."""
    conn = store.connect()
    try:
        job = queue_store.find(conn, job_id)
        queue_store.update(conn, job.seq, settings={
            k: v for k, v in job.settings.items() if k != "cwd"})
    finally:
        conn.close()


def row_after(case, usage, brief, tmp_path, monkeypatch):
    # `first` has no binding: it goes through `holds`, never through `after`.
    jobs(brief, tmp_path, "first", rotation=(("a1", "claude", 3),))
    for job_id in ("d1", "d2"):
        add(brief, tmp_path, "--id", job_id, "--notify", f"lead-{job_id}",
            "--after", "first")
    bad = bad_of(case)
    broken(monkeypatch, tick._Tick, "_after", bad, lambda self, job: job.job_id)
    return Row("after", bad, plain(usage))


def row_scope(case, usage, brief, tmp_path, monkeypatch):
    # `plain`'s last run was not lost: it never reads a scope.
    jobs(brief, tmp_path, "plain", "d1", "d2", rotation=(("a1", "claude", 3),))
    for job_id in ("d1", "d2"):
        lost(job_id)
    bad = bad_of(case)
    broken(monkeypatch, tick.jobcap, "scope_left", bad,
           lambda row, **k: row.request_id.removeprefix("old-"),
           good=lambda row, **k: None)
    return Row("scope", bad, plain(usage))


def row_place(case, usage, brief, tmp_path, monkeypatch):
    # `plain` sets no `--cwd`: it holds no place before the walk.
    jobs(brief, tmp_path, "plain", "d1", "d2", rotation=(("a1", "claude", 3),))
    no_place("plain")
    assert tick.job_place(find("plain")) is None and tick.job_place(find("d1"))
    bad = bad_of(case)
    broken(monkeypatch, tick, "_busy", bad, lambda place, job, held: job.job_id)
    return Row("place", bad, plain(usage))


def row_room(case, usage, brief, tmp_path, monkeypatch):
    jobs(brief, tmp_path, "d1", "d2")
    bad = bad_of(case)
    broken(monkeypatch, tick._Tick, "_room", bad, lambda self, item, job: job.job_id)
    return Row("room a1", bad, plain(usage))


def row_walk(case, usage, brief, tmp_path, monkeypatch):
    jobs(brief, tmp_path, "d1", "d2")
    bad = bad_of(case)
    raise_for(monkeypatch, "_walk_one", set(bad), "the walk broke")
    return Row("walk", bad, plain(usage))


def row_fork_base(case, usage, brief, tmp_path, monkeypatch):
    jobs(brief, tmp_path, "d1", "d2")
    bad = bad_of(case)

    def decide(self, job, item, *, on_read):
        on_read()

    broken(monkeypatch, forkbase.Bases, "decide", bad, lambda self, job, item, **k:
           job.job_id, good=decide)
    return Row("fork base a1", bad, plain(usage))


def row_start(case, usage, brief, tmp_path, monkeypatch):
    jobs(brief, tmp_path, "d1", "d2")
    bad = bad_of(case)
    launcher = BrokenAdapter(set(bad))
    return Row("start claude", bad,
               lambda n: tick.tick(room_api=usage, teller=None, launch=launcher))


def row_command(case, usage, brief, tmp_path, monkeypatch):
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True,
                                                    "queue.commands_max": 4})
    write_rotation(("a1", "claude", 1))
    for job_id in ("d1", "d2"):
        (tmp_path / job_id).mkdir()
        queue.add(queue.Asked(command=True, argv=(sys.executable, "-c", "pass"),
                              job_id=job_id, cwd=str(tmp_path / job_id),
                              caller_cwd=str(tmp_path), notify=f"lead-{job_id}"))
    bad = bad_of(case)
    raise_for(monkeypatch, "_start_command", set(bad), "the waiter can't be started")
    return Row("command", bad, plain(usage))


def row_base_build(case, usage, brief, tmp_path, monkeypatch):
    running(usage, brief, tmp_path, "d1", "d2")
    for job_id in ("d1", "d2"):
        end_row(find(job_id).request_id)
    ticked(usage)
    assert all(find(j).ended for j in ("d1", "d2"))
    bad = bad_of(case)
    seqs = {find(j).seq: j for j in ("d1", "d2")}
    monkeypatch.setattr(queue_store, "building",
                        lambda conn: [SimpleNamespace(job_seq=s) for s in seqs])
    broken(monkeypatch, forkbase.Bases, "_end", bad, lambda self, base, job: job.job_id,
           good=lambda self, base, job: SimpleNamespace(state="ready"))
    return Row("base build", bad, plain(usage))


def row_base_entry(case, usage, brief, tmp_path, monkeypatch):
    jobs(brief, tmp_path, "d1", "d2", rotation=(("a1", "claude", 2),))
    for job_id in ("d1", "d2"):
        settings_of(job_id, base={"entry": "a1"})
    bad = bad_of(case)
    broken(monkeypatch, forkbase.Bases, "refusal", bad, lambda self, job: job.job_id)
    return Row("base entry", bad, plain(usage))


def row_displace(case, usage, brief, tmp_path, monkeypatch):
    running(usage, brief, tmp_path, "d1", "d2")
    for job_id in ("d1", "d2"):
        settings_of(job_id, base={"entry": "a1"})
    for job_id in ("o1", "o2"):
        add(brief, tmp_path, "--id", job_id)
    # The gate holds their starts, so each pass asks for the same displacements.
    gate_holds(monkeypatch, {"o1", "o2"})
    # Each ordinary job ends the first base its lane needs: with d1 broken, both ask d1.
    bad = ("d1",) if case == "all" else ("d2",)

    def displaced(self, base_job, job):
        self._finished("displace", base_job)
        return True

    broken(monkeypatch, tick._Tick, "_displace_one", bad,
           lambda self, base_job, job: base_job.job_id, good=displaced)
    return Row("displace", bad, plain(usage))


def row_wrap_up(case, usage, brief, tmp_path, monkeypatch):
    running(usage, brief, tmp_path, "d1", "d2")
    bad = bad_of(case)

    def asked(self, job):
        self._finished("wrap-up", job)

    broken(monkeypatch, tick._Tick, "_wrap_up", bad, lambda self, job: job.job_id,
           good=asked)
    return Row("wrap-up", bad, plain(usage))


def row_notice(case, usage, brief, tmp_path, monkeypatch):
    jobs(brief, tmp_path, "d1", "d2")
    conn = store.connect()
    try:
        for job_id in ("d1", "d2"):
            job = queue_store.find(conn, job_id)
            tick._add_notices(conn, job, f"queue: a word for {job_id}", f"probe:{job.seq}",
                              needs=queue_store.NEEDS_LEAD)
            conn.commit()
    finally:
        conn.close()
    bad = bad_of(case)
    seqs = {find(j).seq: j for j in ("d1", "d2")}
    broken(monkeypatch, tick, "_tell_one", bad,
           lambda conn, teller, event, heads_up: seqs.get(event.job_seq),
           good=lambda *a: True)
    return Row("notice", bad, plain(usage))


def row_stall(case, usage, brief, tmp_path, monkeypatch):
    jobs(brief, tmp_path, "first", rotation=(("a1", "claude", 1),))
    ticked(usage)
    jobs(brief, tmp_path, "d1", "d2", rotation=(("a1", "claude", 1),))
    ticked(usage)
    long_ago = store.stamp(datetime.now(timezone.utc) - timedelta(hours=2))
    for job_id in ("d1", "d2"):
        assert find(job_id).state == "waiting"
        settings_of(job_id, waits_since=long_ago)
    bad = bad_of(case)
    broken(monkeypatch, tick, "_held_behind", bad, lambda conn, job: job.job_id)
    return Row("stall", bad, plain(usage))


def row_no_entry(case, usage, brief, tmp_path, monkeypatch):
    jobs(brief, tmp_path, "d1", "d2")
    # No entry accepts their work: they wait on it, and have waited three days.
    monkeypatch.setattr(tick._Tick, "_holds",
                        lambda self, job, held_places: [f"{tick.NO_ENTRY} {job.work}"])
    ticked(usage)
    long_ago = store.stamp(datetime.now(timezone.utc) - timedelta(days=3))
    for job_id in ("d1", "d2"):
        assert find(job_id).settings.get("no_entry_since")
        settings_of(job_id, no_entry_since=long_ago)
    bad = bad_of(case)
    broken(monkeypatch, tick, "_held_behind_words", bad, lambda conn, job: job.job_id)
    return Row("no-entry", bad, plain(usage))


def row_reminder(case, usage, brief, tmp_path, monkeypatch):
    jobs(brief, tmp_path, "d1", "d2")
    for job_id in ("d1", "d2"):
        queue.hold(job_id, teller=None)
    bad = bad_of(case)

    def key_of(conn, job, text, key, **kwargs):
        return job.job_id if key.startswith("hold-reminder:") else None

    broken(monkeypatch, tick, "_add_notices", bad, key_of)
    later = datetime.now(timezone.utc) + timedelta(hours=2)
    return Row("reminder", bad,
               lambda n: ticked(usage, at=later + timedelta(minutes=n)))


ROWS = {"after": row_after,
        "base build": row_base_build,
        "base entry": row_base_entry,
        "check": row_check,
        "command": row_command,
        "displace": row_displace,
        "fork base": row_fork_base,
        "holds": row_holds,
        "no-entry": row_no_entry,
        "notice": row_notice,
        "place": row_place,
        "reap": row_reap,
        "reminder": row_reminder,
        "room": row_room,
        "scope": row_scope,
        "settle": row_settle,
        "stall": row_stall,
        "start": row_start,
        "walk": row_walk,
        "wrap-up": row_wrap_up}


def test_every_act_has_a_row():
    assert set(ROWS) == set(tick.ACTS)
    assert {tick.act_of(name) for name in ("room a1", "start claude", "fork base a1")} \
        == set(tick.NAMED_ACTS)
    with pytest.raises(ValueError):
        tick.act_of("base")


def fault_words(job_id: str) -> list[str]:
    return [e.detail["text"] for e in notices_of(job_id) if TOLD in e.detail["text"]]


@pytest.mark.parametrize("act", sorted(ROWS))
def test_an_act_that_breaks_for_every_job_that_does_it_is_the_passes(
        act, usage, brief, tmp_path, monkeypatch):
    row = ROWS[act]("all", usage, brief, tmp_path, monkeypatch)
    for n in range(3):
        row.tick(n)
    stamp = tick.read_stamp()
    assert (stamp["failed_passes"], stamp["step"]) == (3, row.name)
    for job_id in row.bad:
        job = find(job_id)
        assert fault_words(job_id) == []
        assert not (job.reason or "").startswith(queue_store.PUT_ASIDE)
        if job.state != "held":
            kept = job.settings["faults"]
            assert (kept["step"], kept["passes"], kept["others_through"]) == \
                (row.name, 3, False)


@pytest.mark.parametrize("act", sorted(ROWS))
def test_an_act_that_breaks_for_one_job_beside_one_that_finishes_it_is_that_jobs(
        act, usage, brief, tmp_path, monkeypatch):
    row = ROWS[act]("one", usage, brief, tmp_path, monkeypatch)
    for n in range(3):
        row.tick(n)
    assert tick.read_stamp()["failed_passes"] == 0
    (job_id,) = row.bad
    job = find(job_id)
    if act == "reminder":
        # A job held when it is read again is left as it is.
        assert (job.state, fault_words(job_id)) == ("held", [])
        return
    assert job.settings["faults"]["step"] == row.name
    assert job.settings["faults"]["others_through"] is True
    words = fault_words(job_id)
    assert len(words) == 1
    assert f"at {row.name}" in words[0]
    if job.state == "held":
        assert job.reason.startswith(queue_store.PUT_ASIDE)


def test_a_settle_fault_beside_a_running_job_not_yet_ended_is_the_passes(
        usage, brief, tmp_path, monkeypatch):
    running(usage, brief, tmp_path, "bad", "plain")
    end_row(find("bad").request_id)
    raise_for_all = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no result"))  # noqa: E731
    monkeypatch.setattr(tick, "settle", raise_for_all)
    for _ in range(3):
        ticked(usage)
    # `plain` read its row and its end, and settled nothing: no job through `settle`.
    assert_the_passes(("bad",), "settle")
    assert find("plain").state == "running"


def test_a_room_read_that_breaks_for_all_beside_two_base_jobs_on_two_entries_holds_none(
        usage, brief, tmp_path, monkeypatch):
    write_rotation(("a1", "claude", 2), ("b1", "codex", 2))
    add(brief, tmp_path, "--id", "ba", "--notify", "lead-a", "--harness", "claude")
    add(brief, tmp_path, "--id", "bb", "--notify", "lead-b", "--harness", "codex")
    settings_of("ba", base={"entry": "a1"})
    settings_of("bb", base={"entry": "b1"})
    monkeypatch.setattr(tick._Tick, "_room", lambda self, item, job: (_ for _ in ()).throw(
        RuntimeError("the usage store can't be read")))
    for _ in range(3):
        ticked(usage)
    # Each base job got through `base entry`, never through its own entry's room.
    assert tick.read_stamp()["failed_passes"] == 3
    for job_id, entry in (("ba", "a1"), ("bb", "b1")):
        kept = find(job_id).settings["faults"]
        assert (kept["step"], kept["others_through"]) == (f"room {entry}", False)
        assert find(job_id).state == "waiting"
        assert fault_words(job_id) == []


def test_one_entrys_room_read_that_breaks_beside_a_start_on_another_entry_is_the_passes(
        usage, brief, tmp_path, monkeypatch):
    write_rotation(("a1", "claude", 2), ("b1", "codex", 2))
    add(brief, tmp_path, "--id", "on-a", "--notify", "lead-a", "--harness", "claude")
    add(brief, tmp_path, "--id", "on-b", "--notify", "lead-b", "--harness", "codex")
    real = tick._Tick._room

    def room(self, item, job):
        if item.name == "a1":
            raise RuntimeError("a1's usage can't be read")
        return real(self, item, job)

    monkeypatch.setattr(tick._Tick, "_room", room)
    for _ in range(3):
        ticked(usage)
    assert find("on-b").state == "running"
    assert_the_passes(("on-a",), "room a1")


def test_a_scope_read_that_breaks_for_a_lost_run_beside_two_plain_jobs_is_the_passes(
        usage, brief, tmp_path, monkeypatch):
    jobs(brief, tmp_path, "lost", "p1", "p2", rotation=(("a1", "claude", 3),))
    lost("lost")
    reads = []

    def scope_left(row, **kwargs):
        reads.append(row.request_id)
        raise RuntimeError("the cgroup tree can't be read")

    monkeypatch.setattr(tick.jobcap, "scope_left", scope_left)
    for _ in range(3):
        ticked(usage)
    # p1 and p2 went through `holds`, never through `scope`.
    assert_the_passes(("lost",), "scope")
    assert find("lost").state == "waiting"
    assert {find(j).state for j in ("p1", "p2")} == {"running"}
    # It reads as held by its fault at each caller of the pass: one read a pass.
    assert reads == ["old-lost"] * 3


def room_breaks_for(monkeypatch, bad: set[str]) -> None:
    """The room read of `a1` breaks for the jobs in `bad`, a set the test may change."""
    real = tick._Tick._room

    def room(self, item, job):
        if job.job_id in bad:
            raise RuntimeError("its room can't be read")
        return real(self, item, job)

    monkeypatch.setattr(tick._Tick, "_room", room)


def test_two_jobs_that_fault_at_one_act_beside_one_that_finishes_it_are_the_passes(
        usage, brief, tmp_path, monkeypatch):
    jobs(brief, tmp_path, "b1", "b2", "good", rotation=(("a1", "claude", 5),))
    room_breaks_for(monkeypatch, {"b1", "b2"})
    for _ in range(3):
        ticked(usage)
    assert find("good").state == "running"
    stamp = tick.read_stamp()
    assert (stamp["failed_passes"], stamp["step"]) == (3, "room a1")
    assert stamp["words"] == "its room can't be read (jobs b1, b2)"
    for job_id in ("b1", "b2"):
        kept = find(job_id).settings["faults"]
        assert (kept["passes"], kept["others_through"]) == (3, True)
        assert find(job_id).state == "waiting"
        assert notices_of(job_id) == []
    # Alone at the act once b2 is gone, b1's count goes on: it is put aside at once.
    queue.remove("b2")
    ticked(usage)
    assert tick.read_stamp()["failed_passes"] == 0
    held = find("b1")
    assert (held.state, held.reason) == ("held", "put aside: its room can't be read")
    assert len(fault_words("b1")) == 1


def test_a_job_put_aside_at_an_act_keeps_another_from_being_put_aside_there(
        usage, brief, tmp_path, monkeypatch):
    jobs(brief, tmp_path, "first", "g1", rotation=(("a1", "claude", 5),))
    bad = {"first"}
    room_breaks_for(monkeypatch, bad)
    for _ in range(3):
        ticked(usage)
    assert find("first").state == "held"
    bad.clear()
    bad.add("second")
    jobs(brief, tmp_path, "second", "g2", rotation=(("a1", "claude", 5),))
    for _ in range(3):
        ticked(usage)
    # first claims the act: second's fault is the pass's, and its count goes on.
    assert find("g2").state == "running"
    assert tick.read_stamp()["failed_passes"] == 3
    assert tick.read_stamp()["words"] == "its room can't be read (job second)"
    kept = find("second").settings["faults"]
    assert (find("second").state, kept["passes"], kept["others_through"]) == \
        ("waiting", 3, True)
    assert fault_words("second") == []
    # Released with its fault gone, first ends its claim; second is put aside alone.
    queue.release("first")
    ticked(usage)
    assert find("first").state == "running"
    assert tick.read_stamp()["failed_passes"] == 0
    assert find("second").state == "held"
    assert len(fault_words("second")) == 1


def test_two_running_jobs_that_fault_at_one_act_are_told_only_once_one_is_alone(
        usage, brief, tmp_path, monkeypatch):
    jobs(brief, tmp_path, "r1", "r2", "good", rotation=(("a1", "claude", 3),))
    ticked(usage)
    assert {find(j).state for j in ("r1", "r2", "good")} == {"running"}
    ids = {find(j).request_id: j for j in ("r1", "r2")}
    bad = {"r1", "r2"}
    broken(monkeypatch, tick, "end_of", bad, lambda conn, row: ids.get(row.request_id))
    for _ in range(3):
        ticked(usage)
    stamp = tick.read_stamp()
    assert (stamp["failed_passes"], stamp["step"]) == (3, "reap")
    assert stamp["words"] == "it broke (jobs r1, r2)"
    for job_id in ("r1", "r2"):
        assert find(job_id).state == "running"
        assert find(job_id).settings["faults"]["passes"] == 3
        assert fault_words(job_id) == []
    # r2's fault is gone: r1 is alone at the act, and is told at once.
    bad.discard("r2")
    ticked(usage)
    assert tick.read_stamp()["failed_passes"] == 0
    assert find("r1").state == "running"
    assert len(fault_words("r1")) == 1 and fault_words("r2") == []


def test_the_failed_passes_words_name_three_jobs_then_how_many_more(
        usage, brief, tmp_path, monkeypatch):
    names = ("j1", "j2", "j3", "j4", "j5")
    jobs(brief, tmp_path, *names, rotation=(("a1", "claude", 5),))
    room_breaks_for(monkeypatch, set(names))
    ticked(usage)
    assert tick.read_stamp()["words"] == "its room can't be read (jobs j1, j2, j3 and 2 more)"
