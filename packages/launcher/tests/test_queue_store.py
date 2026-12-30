"""The run queue's store: jobs and their events in the launch log, one job not yet ended
per id, updates guarded by state, notices kept once, the sweep by age, and
`log --table queue`."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from moxi_launcher import cli, queue_store, store

T0 = datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc)


def at(days: float = 0) -> str:
    return store.stamp(T0 + timedelta(days=days))


@pytest.fixture
def conn(tmp_path):
    store_conn = store.connect(tmp_path / "launcher.db")
    yield store_conn
    store_conn.close()


def add(conn, job_id="fix-typo", **kw):
    base = dict(job_id=job_id, by="ana", work="build", harness="any", chain=job_id,
                notify=None, cwd="/work/site", brief="Fix the typo.", settings={},
                at=at())
    return queue_store.add(conn, **{**base, **kw})


def test_a_job_is_added_waiting_with_its_event(conn):
    job = add(conn, settings={"one_per": "repo"})
    assert (job.state, job.runs, job.settings) == ("waiting", [], {"one_per": "repo"})
    [event] = queue_store.events(conn, job.seq)
    assert (event.kind, event.detail["by"]) == ("added", "ana")


def test_an_add_decision_changes_jobs_atomically_and_rolls_back_on_refusal(conn):
    old = add(conn, job_id="old")
    waiter = add(conn, job_id="waiter", settings={"after": old.seq})

    def change(new, open_jobs):
        assert [job.job_id for job in open_jobs] == ["old", "waiter"]
        return [
            queue_store.AddChange(new.seq, {"chain": old.chain}),
            queue_store.AddChange(old.seq, {"state": "removed", "reason": "replaced"},
                                  (queue_store.NewEvent("removed", {"job": new.job_id}),)),
            queue_store.AddChange(waiter.seq, {"settings": {"after": new.seq}}),
        ]

    new = add(conn, job_id="new", chain="new", decide=change)
    assert (new.chain, queue_store.get(conn, old.seq).state,
            queue_store.get(conn, waiter.seq).settings) == (
                "old", "removed", {"after": new.seq})

    def refuse(_new, _open_jobs):
        raise ValueError("no")

    with pytest.raises(ValueError, match="no"):
        add(conn, job_id="rolled-back", decide=refuse)
    assert queue_store.find(conn, "rolled-back") is None
    assert queue_store.get(conn, old.seq).state == "removed"


def test_an_id_held_by_a_job_not_yet_ended_is_refused_and_an_ended_ones_is_free(conn):
    first = add(conn)
    with pytest.raises(queue_store.IdInUse) as caught:
        add(conn)
    assert caught.value.code == "id-in-use"
    queue_store.update(conn, first.seq, state="done")
    second = add(conn)
    assert second.seq != first.seq
    assert queue_store.find(conn, "fix-typo").seq == second.seq
    queue_store.update(conn, second.seq, state="removed")
    assert queue_store.find(conn, "fix-typo").seq == second.seq


def test_an_update_guarded_by_state_changes_nothing_from_another_state(conn):
    job = add(conn)
    assert queue_store.update(conn, job.seq, expect=("running",), state="done") is None
    assert queue_store.get(conn, job.seq).state == "waiting"
    runs = [{"n": 1, "request_id": "r-1"}]
    done = queue_store.update(conn, job.seq, expect=("waiting",), state="launching",
                              request_id="r-1", runs=runs,
                              events=[queue_store.NewEvent("launching", {"run": 1})])
    assert (done.state, done.runs, done.ended_at) == ("launching", runs, None)
    assert queue_store.of_request(conn, "r-1").seq == job.seq
    ended = queue_store.update(conn, job.seq, state="failed", reason="exit 3", at=at(1))
    assert ended.ended_at == at(1)
    assert [e.kind for e in queue_store.events(conn, job.seq)] == ["added", "launching"]


def test_a_notice_is_kept_once_and_marked_told(conn):
    job = add(conn)
    assert queue_store.add_event(conn, job, "notice", {"to": ["lead"], "text": "x"},
                                 once_key="k1")
    assert not queue_store.add_event(conn, job, "notice", {"to": ["lead"], "text": "x"},
                                     once_key="k1")
    [notice] = queue_store.untold(conn)
    assert queue_store.untold(conn, job.seq) == [notice]
    queue_store.set_told(conn, notice.id, {"key": ["queue", "1"], "state": "sent"})
    assert queue_store.untold(conn) == []
    assert queue_store.get_event(conn, notice.id).told["state"] == "sent"
    assert queue_store.has_once(conn, "k1")


def test_stage_jobs_reads_every_open_state_and_only_lately_ended_jobs(conn):
    step = {"round_step": {"round": "site/fix", "stage": "B2", "step": "build",
                           "role": "builder"}}
    made = []
    for state in (one for one in queue_store.STATES if one not in queue_store.ENDED):
        job = add(conn, job_id=state, settings=step if state == "waiting" else {})
        if state != "waiting":
            job = queue_store.update(conn, job.seq, state=state)
        made.append(job)
    old = add(conn, job_id="old")
    queue_store.update(conn, old.seq, state="done", at=at(1))
    recent = add(conn, job_id="recent", settings=step)
    queue_store.update(conn, recent.seq, state="failed", at=at(3))

    rows = queue_store.stage_jobs(conn, at(2))

    assert [row["job_id"] for row in rows] == [job.job_id for job in made] + ["recent"]
    assert rows[0] == {"job_id": "waiting", "state": "waiting",
                       "work_dir": "/work/site", "round": "site/fix", "stage": "B2",
                       "step": "build", "ended_at": None, "reason": None,
                       "requeues": 0, "requeued": False, "requeue_at": None,
                       "run_ids": [], "brief_round": None, "brief_stage": None}
    assert rows[-1]["ended_at"] == at(3)


def test_the_sweep_deletes_old_ended_jobs_and_keeps_their_end_on_a_binding(conn):
    old = add(conn, job_id="old")
    queue_store.update(conn, old.seq, state="failed", at=at(0))
    waiting = add(conn, job_id="next", settings={"after": [{"id": "old", "seq": old.seq}]})
    young = add(conn, job_id="young")
    queue_store.update(conn, young.seq, state="done", at=at(80))
    gone = queue_store.sweep(conn, 90, at=at(95))
    assert gone == {"queue_jobs": 1, "queue_events": 1}
    assert queue_store.get(conn, old.seq) is None
    assert queue_store.get(conn, young.seq) is not None
    after = queue_store.get(conn, waiting.seq).settings["after"]
    assert after == [{"id": "old", "seq": None, "end": "failed"}]


def test_the_sweep_keeps_a_job_until_every_notice_obligation_is_resolved(conn):
    old = add(conn, job_id="old")
    queue_store.update(conn, old.seq, state="done", at=at(0), events=[
        queue_store.NewEvent("notice", {"to": ["lead"], "text": "done"})])
    [notice] = [event for event in queue_store.events(conn, old.seq)
                if event.kind == "notice"]
    queue_store.set_told(conn, notice.id, {"state": "incomplete", "resolved": False})
    assert queue_store.sweep(conn, 90, at=at(95)) == {
        "queue_jobs": 0, "queue_events": 0}
    queue_store.set_told(conn, notice.id, {"state": "incomplete", "resolved": True})
    assert queue_store.sweep(conn, 90, at=at(95)) == {
        "queue_jobs": 1, "queue_events": 2}


def test_log_table_queue_lists_events_newest_first(conn):
    job = add(conn)
    queue_store.add_event(conn, job, "hold", {"reason": "folder-busy other"}, at=at(1))
    lines = [cli.table_line("queue", e) for e in store.table(conn, "queue")]
    assert lines[0].endswith("fix-typo  hold  folder-busy other")
    assert "added" in lines[1]


def test_an_event_carries_a_step_key_and_a_refused_steps_has_no_job(conn):
    """The table holds a round step's key from its first version: an event a step's pull
    writes names the step, with no job when its add was refused."""
    columns = [row[1] for row in conn.execute("PRAGMA table_info(queue_events)")]
    assert "step_key" in columns
    key = ["site/fix", "stage-1", "build", "ab" * 32]
    cursor = conn.execute("INSERT INTO queue_events (at, kind, detail_json, step_key) "
                          "VALUES (?, 'pull-refused', '{}', ?)", (at(), json.dumps(key)))
    conn.commit()
    event = queue_store.get_event(conn, cursor.lastrowid)
    assert (event.job_seq, event.step_key) == (None, tuple(key))
    assert event.as_json()["step_key"] == key
    job = add(conn)
    [added] = queue_store.events(conn, job.seq)
    assert added.step_key is None


def test_a_move_ranks_the_jobs_named_below_every_rank_in_the_order_named(conn):
    made = {job_id: add(conn, job_id=job_id) for job_id in ("a", "b", "c", "d")}
    ranked = queue_store.write_first_ranks(conn, ["c", "a"])
    assert [job.job_id for job in queue_store.walk_order(
        queue_store.jobs(conn, queue_store.PICKABLE))] == ["c", "a", "b", "d"]
    c, a = (queue_store.get(conn, made[job_id].seq) for job_id in ("c", "a"))
    assert c.first_rank < a.first_rank
    assert [(one.job.job_id, one.position, one.walked) for one in ranked] == [
        ("c", 1, 4), ("a", 2, 4)]
    assert queue_store.events(conn, c.seq)[-1].detail == {
        "rank": c.first_rank, "position": 1, "walked": 4}
    assert queue_store.events(conn, a.seq)[-1].detail["position"] == 2


def test_later_moves_go_ahead_and_clear_puts_a_job_back_in_added_order(conn):
    made = {job_id: add(conn, job_id=job_id) for job_id in ("a", "b", "c", "d")}
    queue_store.write_first_ranks(conn, ["c", "a"])
    queue_store.write_first_ranks(conn, ["d"])
    assert [j.job_id for j in queue_store.walk_order(queue_store.jobs(conn))] == [
        "d", "c", "a", "b"]
    queue_store.write_first_ranks(conn, ["a"])
    assert [j.job_id for j in queue_store.walk_order(queue_store.jobs(conn))] == [
        "a", "d", "c", "b"]
    old_rank = queue_store.get(conn, made["d"].seq).first_rank
    queue_store.write_first_ranks(conn, ["d"], clear=True)
    assert [j.job_id for j in queue_store.walk_order(queue_store.jobs(conn))] == [
        "a", "c", "b", "d"]
    d = queue_store.get(conn, made["d"].seq)
    assert "first_rank" not in d.settings
    event = queue_store.events(conn, d.seq)[-1]
    assert (event.kind, event.detail) == (
        "first-cleared", {"rank": old_rank, "position": 4, "walked": 4})


def test_a_continuation_is_walked_before_a_moved_waiting_job(conn):
    a = add(conn, job_id="a")
    add(conn, job_id="b")
    c = add(conn, job_id="c")
    queue_store.write_first_ranks(conn, ["b"])
    queue_store.update(conn, c.seq, state="continuing")
    assert [j.job_id for j in queue_store.walk_order(queue_store.jobs(conn))] == [
        "c", "b", "a"]
    queue_store.write_first_ranks(conn, ["a"])
    queue_store.write_first_ranks(conn, ["c"])
    assert [j.job_id for j in queue_store.walk_order(queue_store.jobs(conn))] == [
        "c", "a", "b"]


def test_a_held_job_is_not_walked_and_keeps_its_rank(conn):
    add(conn, job_id="a")
    c = add(conn, job_id="c")
    queue_store.write_first_ranks(conn, ["c"])
    rank = queue_store.get(conn, c.seq).first_rank
    held = queue_store.update(conn, c.seq, state="held")
    assert held.first_rank == rank
    assert c.seq not in queue_store.positions(queue_store.jobs(conn))
    assert [j.job_id for j in queue_store.walk_order(queue_store.jobs(conn))] == ["a"]
    [moved] = queue_store.write_first_ranks(conn, ["c"])
    assert (moved.position, moved.job.first_rank is not None) == (None, True)
    assert queue_store.events(conn, c.seq)[-1].detail["position"] is None


@pytest.mark.parametrize(("job_ids", "state", "code"), [
    (["a", "a"], None, "named-twice"),
    (["a", "nope"], None, "no-job"),
    (["a", "r"], "running", "not-waiting"),
    (["a", "l"], "launching", "not-waiting"),
    (["a", "e"], "done", "ended"),
])
def test_a_refusal_writes_nothing_for_any_job_named(conn, job_ids, state, code):
    a = add(conn, job_id="a", settings={"kept": 1})
    if state is not None:
        other = add(conn, job_id=job_ids[-1])
        queue_store.update(conn, other.seq, state=state)
    before_settings = dict(queue_store.get(conn, a.seq).settings)
    before_events = queue_store.events(conn, a.seq)
    with pytest.raises(queue_store.FirstRefused) as caught:
        queue_store.write_first_ranks(conn, job_ids)
    assert caught.value.code == code
    if state is not None:
        assert state in caught.value.problem
    assert queue_store.get(conn, a.seq).settings == before_settings
    assert queue_store.events(conn, a.seq) == before_events
    if state == "done":
        with pytest.raises(queue_store.FirstRefused) as clear_caught:
            queue_store.write_first_ranks(conn, ["e"], clear=True)
        assert clear_caught.value.code == "ended"


def test_clear_takes_a_running_job_and_leaves_one_with_no_rank(conn):
    a = add(conn, job_id="a")
    b = add(conn, job_id="b", settings={"kept": 2})
    queue_store.write_first_ranks(conn, ["a"])
    queue_store.update(conn, a.seq, state="running")
    before = queue_store.events(conn, b.seq)
    ranked = queue_store.write_first_ranks(conn, ["a", "b"], clear=True)
    assert [(one.job.job_id, one.changed) for one in ranked] == [("a", True), ("b", False)]
    assert "first_rank" not in queue_store.get(conn, a.seq).settings
    assert queue_store.get(conn, b.seq).settings == {"kept": 2}
    assert queue_store.events(conn, b.seq) == before


def test_every_other_settings_write_keeps_the_rank(conn):
    a = add(conn, job_id="a")
    stale = queue_store.get(conn, a.seq)
    queue_store.write_first_ranks(conn, ["a"])
    moved_rank = queue_store.get(conn, a.seq).first_rank
    kept = queue_store.update(conn, a.seq,
                              settings={**stale.settings, "waits_since": "x"})
    assert (kept.first_rank, kept.settings["waits_since"]) == (moved_rank, "x")
    kept = queue_store.update(conn, a.seq, settings={"first_rank": 99})
    assert kept.first_rank == moved_rank
    b = add(conn, job_id="b")
    assert "first_rank" not in queue_store.update(
        conn, b.seq, settings={"first_rank": -9}).settings
    c = add(conn, job_id="c", settings={"first_rank": -5})
    assert "first_rank" not in c.settings


def test_the_sweep_keeps_the_rank_of_a_job_it_rewrites(conn):
    old = add(conn, job_id="old")
    queue_store.update(conn, old.seq, state="failed", at=at())
    waiting = add(conn, job_id="next",
                  settings={"after": [{"id": "old", "seq": old.seq}]})
    queue_store.write_first_ranks(conn, ["next"])
    rank = queue_store.get(conn, waiting.seq).first_rank
    queue_store.sweep(conn, 90, at=at(95))
    found = queue_store.get(conn, waiting.seq)
    assert found.settings["after"] == [{"id": "old", "seq": None, "end": "failed"}]
    assert found.first_rank == rank


def test_no_schema_step_and_jobs_without_the_key_keep_added_order(conn):
    a = add(conn, job_id="a")
    b = add(conn, job_id="b", settings={"one_per": "repo"})
    c = add(conn, job_id="c")
    queue_store.update(conn, c.seq, state="continuing")
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 18 == len(store.STEPS)
    assert [queue_store.get(conn, job.seq).first_rank for job in (a, b, c)] == [
        None, None, None]
    assert [job.job_id for job in queue_store.walk_order(queue_store.jobs(conn))] == [
        "c", "a", "b"]


def _row_and_events(conn, seq: int) -> tuple[dict, list[dict]]:
    return (queue_store.get(conn, seq).as_json(),
            [event.as_json() for event in queue_store.events(conn, seq)])


def test_a_replace_writes_brief_settings_columns_and_event_in_the_jobs_own_row(conn):
    job = add(conn, job_id="j", settings={"one_per": "repo", "level": "high"})
    other = add(conn, job_id="other")
    queue_store.write_first_ranks(conn, ["j"])
    was = queue_store.get(conn, job.seq)

    def decide(row, open_jobs):
        assert row.seq == job.seq
        assert [one.job_id for one in open_jobs] == ["other"]

    new = queue_store.replace(
        conn, was, brief="Fix the other typo.",
        settings={"one_per": "lane", "level": "high"},
        columns={"work": "check", "notify": "lead", "cwd": "/work/other",
                 "harness": "claude"},
        event=queue_store.NewEvent("replaced", {"by": "ana"}), decide=decide, at=at(1))
    assert (new.seq, new.job_id, new.chain, new.state, new.created_at, new.first_rank) == (
        was.seq, "j", "j", "waiting", was.created_at, was.first_rank)
    assert (new.brief, new.work, new.notify, new.cwd, new.harness) == (
        "Fix the other typo.", "check", "lead", "/work/other", "claude")
    assert new.settings == {"one_per": "lane", "level": "high",
                            queue_store.FIRST_RANK: was.first_rank}
    [event] = [e for e in queue_store.events(conn, job.seq) if e.kind == "replaced"]
    assert (event.detail, event.at) == ({"by": "ana"}, at(1))
    assert queue_store.get(conn, other.seq).brief == "Fix the typo."


def test_a_replace_refused_inside_its_write_leaves_the_row_and_its_events(conn):
    job = add(conn, job_id="j")
    add(conn, job_id="other")
    before = _row_and_events(conn, job.seq)

    def refuse(row, open_jobs):
        raise RuntimeError("refused")

    with pytest.raises(RuntimeError, match="refused"):
        queue_store.replace(conn, job, brief="New.", settings={"x": 1}, columns={},
                            event=queue_store.NewEvent("replaced"), decide=refuse)
    assert _row_and_events(conn, job.seq) == before
    with pytest.raises(store.TooLarge):
        queue_store.replace(conn, job, brief="x" * (store.CAP + 1), settings={},
                            columns={}, event=queue_store.NewEvent("replaced"))
    assert _row_and_events(conn, job.seq) == before
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 18 == len(store.STEPS)


def test_a_replace_writes_nothing_once_the_row_is_not_the_one_checked(conn):
    job = add(conn, job_id="j")
    queue_store.update(conn, job.seq, state="held",
                       settings={"held_from": "waiting"})
    before = _row_and_events(conn, job.seq)
    assert queue_store.replace(conn, job, brief="New.", settings={}, columns={},
                               event=queue_store.NewEvent("replaced")) is None
    assert _row_and_events(conn, job.seq) == before


def test_the_last_ended_are_newest_first_and_a_tie_in_the_order_added(conn):
    for job_id, state, ended in (("a", "done", "2026-01-01T00:00:03Z"),
                                 ("b", "failed", "2026-01-01T00:00:05Z"),
                                 ("c", "removed", "2026-01-01T00:00:01Z"),
                                 ("d", "done", "2026-01-01T00:00:05Z"),
                                 ("e", "done", "2026-01-01T00:00:04Z")):
        job = add(conn, job_id=job_id)
        queue_store.update(conn, job.seq, state=state, at=ended)
    add(conn, job_id="open")
    assert [j.job_id for j in queue_store.last_ended(conn, 3)] == ["b", "d", "e"]
    assert [j.job_id for j in queue_store.last_ended(conn, 10)] == ["b", "d", "e", "a", "c"]
    assert queue_store.last_ended(conn, 0) == []
    assert [j.job_id for j in queue_store.jobs(conn, queue_store.OPEN)] == ["open"]
    assert queue_store.OPEN == ("waiting", "held", "launching", "running", "continuing")
