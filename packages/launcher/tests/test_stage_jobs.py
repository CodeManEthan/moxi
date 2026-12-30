"""The public read of open and lately ended queue jobs, each with the level the queue's
walk takes it at."""

from __future__ import annotations

import pytest

from moxi import store as core_store

from moxi_launcher import api, levels_read, queue_store, store
from test_queue_levels import LevelRounds, NoRound, at_level

BEFORE = "2026-12-01T10:00:00.000000Z"
SINCE = "2026-12-01T11:00:00.000000Z"
AFTER = "2026-12-01T12:00:00.000000Z"


def add(job_id: str, *, state: str = "waiting", step: bool = False,
        ended_at: str | None = None, stage: str = "B3", round_name: str = "moxi/example",
        level: str | None = None, brief: str = "Build it.", runs: list | None = None,
        request_id: str | None = None, command: bool = False) -> None:
    conn = store.connect()
    try:
        settings = ({"round_step": {"round": round_name, "stage": stage,
                                     "step": "build", "role": "builder"}}
                    if step else {})
        if level is not None:
            settings[levels_read.LEVEL] = level
        if command:
            settings["argv"] = ["echo", "hi"]
        job = queue_store.add(
            conn, job_id=job_id, by="queue", work="build",
            harness="command" if command else "codex",
            chain=job_id, notify="lead", cwd=f"/work/{job_id}", brief=brief,
            settings=settings, at=BEFORE,
        )
        if runs is not None:
            changes = {"request_id": request_id} if request_id else {}
            queue_store.update(conn, job.seq, runs=runs, **changes)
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
         "round": "moxi/example", "stage": "B3", "step": "build", "ended_at": None,
         "level": None,
         "reason": None, "requeues": 0, "requeued": False, "requeue_at": None,
         "run_ids": [], "brief_round": None, "brief_stage": None},
        {"job_id": "held", "state": "held", "work_dir": "/work/held", "round": None,
         "stage": None, "step": None, "ended_at": None, "level": None,
         "reason": None, "requeues": 0, "requeued": False, "requeue_at": None,
         "run_ids": [], "brief_round": None, "brief_stage": None},
        {"job_id": "running", "state": "running", "work_dir": "/work/running",
         "round": "moxi/example", "stage": "B3", "step": "build", "ended_at": None,
         "level": None,
         "reason": None, "requeues": 0, "requeued": False, "requeue_at": None,
         "run_ids": [], "brief_round": None, "brief_stage": None},
        {"job_id": "recent", "state": "failed", "work_dir": "/work/recent",
         "round": "moxi/example", "stage": "B3", "step": "build",
         "ended_at": AFTER, "level": None,
         "reason": None, "requeues": 0, "requeued": False, "requeue_at": None,
         "run_ids": [], "brief_round": None, "brief_stage": None},
    )
    assert all(type(row) is dict for row in rows)
    assert all(value is None or isinstance(value, str)
               for row in rows for key, value in row.items()
               if key not in ("requeues", "requeued", "run_ids"))
    assert all(type(row["requeues"]) is int for row in rows)
    assert all(row["requeued"] is False for row in rows)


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


# -- the level of each row ---------------------------------------------------------------


@pytest.fixture
def rounds(monkeypatch, tmp_path):
    found = LevelRounds(tmp_path)
    monkeypatch.setattr(levels_read, "installed_api", lambda: found)
    return found


def levels_by_id() -> dict[str, str | None]:
    return {row["job_id"]: row["level"] for row in api.stage_jobs(SINCE)}


def test_each_row_carries_the_level_the_walk_takes_its_job_at(rounds):
    add("plain-build", step=True, stage="B1")
    add("priority-build", step=True, stage="B2")
    add("parked-build", step=True, stage="B4")
    add("running-build", state="running", step=True, stage="B2")
    add("own", level="low")
    add("gone-own", level="hotfix")
    add("none")
    add("ended", state="done", step=True, stage="B2", ended_at=AFTER)
    rounds.answers.update({("moxi/example", "B2"): at_level("priority", 2),
                           ("moxi/example", "B4"): at_level("parked")})

    assert levels_by_id() == {
        "plain-build": "normal", "priority-build": "priority", "parked-build": "parked",
        "running-build": "priority", "own": "low", "gone-own": "normal", "none": None,
        "ended": None}
    assert rounds.level_calls() == [("build_levels", (("moxi/example", "B1"),
                                                      ("moxi/example", "B2"),
                                                      ("moxi/example", "B4")))]


def test_a_round_that_cant_be_read_gives_none_for_its_rows_alone(rounds):
    add("lost", step=True, round_name="moxi/lost")
    add("found", step=True)
    add("own", level="priority")
    rounds.broken["moxi/lost"] = NoRound("no such round")

    assert levels_by_id() == {"lost": None, "found": "normal", "own": "priority"}


@pytest.mark.parametrize("failure", ["levels", "loading", "older"])
def test_levels_that_cant_be_read_give_none_and_no_error(rounds, monkeypatch, failure):
    add("tied", step=True)
    add("own", level="priority")
    if failure == "levels":
        rounds.levels_error = RuntimeError("the config can't be read")
    elif failure == "loading":
        def broken():
            raise RuntimeError("rounds can't be loaded")
        monkeypatch.setattr(levels_read, "installed_api", broken)
    else:
        monkeypatch.setattr(levels_read, "installed_api", lambda: None)

    assert levels_by_id() == {"tied": None, "own": None}


def test_a_read_from_inside_rounds_own_read_block_reads_rounds_again_safely():
    rounds_api = levels_read.installed_api()
    assert rounds_api is not None
    add("tied", step=True)
    add("own")
    with rounds_api.reading():
        assert levels_by_id() == {"tied": None, "own": None}


LINE_ROUND = "proj/example"
ROUND_LINE = (f"Brief for round {LINE_ROUND}, stage B3, role check; lead lead-a; "
              "round folder /home/you/notes/proj/example.\nCheck it.\n")


def test_each_job_gives_its_agent_run_ids_oldest_first():
    add("two", runs=[{"n": 1, "request_id": "r1"}, {"n": 2, "request_id": "r2"}])
    add("unrecorded", runs=[{"n": 1}], request_id="r3")
    add("none")
    add("command", command=True, runs=[{"n": 1, "request_id": "r4"}])
    rows = {row["job_id"]: row["run_ids"] for row in api.stage_jobs(SINCE)}
    assert rows == {"two": ["r1", "r2"], "unrecorded": ["r3"], "none": [], "command": []}


def test_a_run_that_ended_at_its_launch_before_its_harness_started_is_no_agent_run():
    never = {queue_store.NEVER_STARTED: True}
    add("then-ran", state="done", ended_at=AFTER, request_id="r2",
        runs=[{"n": 1, "request_id": "r1", **never},
              {"n": 2, "request_id": "r2", "end": {"outcome": "done"}}])
    add("never", state="failed", ended_at=AFTER, request_id="r3",
        runs=[{"n": 1, "request_id": "r3", **never}])
    add("unrecorded", state="failed", ended_at=AFTER, request_id="r4",
        runs=[{"n": 1, **never}])
    rows = {row["job_id"]: row["run_ids"] for row in api.stage_jobs(SINCE)}
    assert rows == {"then-ran": ["r2"], "never": [], "unrecorded": []}


def test_a_run_whose_session_started_is_an_agent_run_with_no_usage_record():
    # A launch that failed once its harness had started, a run settled with no usage
    # record, and a row written before the mark existed are each kept.
    add("failed-at-once", state="failed", ended_at=AFTER, request_id="r1",
        runs=[{"n": 1, "request_id": "r1"}])
    add("no-record", state="done", ended_at=AFTER, request_id="r2",
        runs=[{"n": 1, "request_id": "r2", "end": {"outcome": "done"}}])
    add("running", state="running", request_id="r3", runs=[{"n": 1, "request_id": "r3"}])
    rows = {row["job_id"]: row["run_ids"] for row in api.stage_jobs(SINCE)}
    assert rows == {"failed-at-once": ["r1"], "no-record": ["r2"], "running": ["r3"]}


def test_a_job_tied_by_rounds_brief_line_alone_is_read_with_its_round_and_stage():
    add("lined", brief=ROUND_LINE, state="done", ended_at=AFTER,
        runs=[{"n": 1, "request_id": "r1"}])
    add("stepped", step=True, brief=ROUND_LINE)
    add("plain")
    rows = {row["job_id"]: row for row in api.stage_jobs(SINCE)}
    lined = rows["lined"]
    assert (lined["round"], lined["stage"], lined["step"]) == (None, None, None)
    assert (lined["brief_round"], lined["brief_stage"]) == ("proj/example", "B3")
    assert lined["run_ids"] == ["r1"]
    assert (rows["stepped"]["round"], rows["stepped"]["brief_round"]) == (
        "moxi/example", None)
    assert (rows["plain"]["brief_round"], rows["plain"]["brief_stage"]) == (None, None)


def test_the_launcher_offers_run_ids_and_the_brief_line_on_interface_19():
    from moxi import modules
    from moxi_launcher import module

    assert 19 in module.INTERFACES
    assert modules.load("launcher", interface=19).api is api
