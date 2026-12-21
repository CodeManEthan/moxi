"""The public read of open and lately ended queue jobs."""

from __future__ import annotations

import pytest

from moxi import store as core_store

from moxi_launcher import api, queue_store, store

BEFORE = "2026-12-01T10:00:00.000000Z"
SINCE = "2026-12-01T11:00:00.000000Z"
AFTER = "2026-12-01T12:00:00.000000Z"


def add(job_id: str, *, state: str = "waiting", step: bool = False,
        ended_at: str | None = None) -> None:
    conn = store.connect()
    try:
        settings = ({"round_step": {"round": "moxi/example", "stage": "B3",
                                     "step": "build", "role": "builder"}}
                    if step else {})
        job = queue_store.add(
            conn, job_id=job_id, by="queue", work="build", harness="codex",
            chain=job_id, notify="lead", cwd=f"/work/{job_id}", brief="Build it.",
            settings=settings, at=BEFORE,
        )
        if state != "waiting":
            queue_store.update(conn, job.seq, state=state, at=ended_at or AFTER)
    finally:
        conn.close()


def test_stage_jobs_gives_plain_rows_for_open_held_and_recently_ended_jobs():
    add("waiting", step=True)
    add("held", state="held")
    add("running", state="running", step=True)
    add("old", state="done", ended_at=BEFORE)
    add("at-bound", state="removed", ended_at=SINCE)
    add("recent", state="failed", step=True, ended_at=AFTER)

    rows = api.stage_jobs(SINCE)

    assert rows == (
        {"job_id": "waiting", "state": "waiting", "work_dir": "/work/waiting",
         "round": "moxi/example", "stage": "B3", "step": "build", "ended_at": None},
        {"job_id": "held", "state": "held", "work_dir": "/work/held", "round": None,
         "stage": None, "step": None, "ended_at": None},
        {"job_id": "running", "state": "running", "work_dir": "/work/running",
         "round": "moxi/example", "stage": "B3", "step": "build", "ended_at": None},
        {"job_id": "recent", "state": "failed", "work_dir": "/work/recent",
         "round": "moxi/example", "stage": "B3", "step": "build",
         "ended_at": AFTER},
    )
    assert all(type(row) is dict for row in rows)
    assert all(value is None or isinstance(value, str)
               for row in rows for value in row.values())


def test_stage_jobs_compares_cutoffs_as_instants():
    ended_at = "2026-12-01T11:00:00.500000Z"
    add("half-second", state="done", ended_at=ended_at)

    assert [row["job_id"] for row in api.stage_jobs("2026-12-01T11:00:00Z")] == [
        "half-second"]
    assert [row["job_id"] for row in api.stage_jobs(
        "2026-12-01T11:00:00+00:00")] == ["half-second"]
    assert api.stage_jobs("2026-12-01T06:00:00.500000-05:00") == ()
    assert api.stage_jobs(ended_at) == ()


@pytest.mark.parametrize("ended_since", [
    "not-a-time",
    "2026-12-01T11:00:00",
])
def test_stage_jobs_refuses_a_cutoff_without_an_iso_8601_offset(ended_since):
    with pytest.raises(ValueError, match="ISO 8601 time.*offset"):
        api.stage_jobs(ended_since)


def test_stage_jobs_with_no_queue_returns_empty_and_makes_nothing():
    db = store.path()
    assert not db.parent.exists()

    assert api.stage_jobs(SINCE) == ()

    assert not db.parent.exists()


def test_stage_jobs_does_not_migrate_a_launch_log_from_before_the_queue():
    db = store.path()
    conn = core_store.connect(db)
    try:
        core_store.migrate(conn, store.STEPS[:1])
    finally:
        conn.close()

    assert api.stage_jobs(SINCE) == ()

    conn = core_store.connect_read_only(db)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 1
        assert conn.execute(
            "SELECT 1 FROM sqlite_schema WHERE name = 'queue_jobs'"
        ).fetchone() is None
    finally:
        conn.close()
