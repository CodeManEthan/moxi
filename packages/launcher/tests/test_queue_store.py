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
