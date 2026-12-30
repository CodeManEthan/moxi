"""A job removed while running ends its run's usage record, as the run's settling does,
so its tokens are read like any other run's."""

from __future__ import annotations

from moxi_launcher import queue, round_step, store, usage_client
from test_run_labels import GROUP, Installed, ROUND_LINE, rotation_entry
from test_tick import (  # noqa: F401 -- the fixtures are used by name
    CALLER_HOMES, Composing, Watching, add, brief, end_row, find, quiet, run_tick)


def launched(usage, brief, tmp_path, monkeypatch, *argv: str):
    """Job `j` launched with `usage` and its run's process gone, not yet settled; `queue
    remove` reads the same `usage`."""
    monkeypatch.setattr(usage_client, "api", lambda: usage)
    monkeypatch.setattr(queue, "end_launch", lambda row, *, env=None: "ended its run")
    add(brief, tmp_path, "--id", "j", *argv)
    run_tick(usage, Composing())
    job = find("j")
    assert job.state == "running", job.reason
    assert job.runs[-1]["usage_job"]
    end_row(job.request_id, lost=True)
    return job


def test_a_job_removed_while_running_ends_its_usage_record_with_its_tokens(
        brief, tmp_path, monkeypatch):
    rotation_entry()
    usage = Watching()
    job = launched(usage, brief, tmp_path, monkeypatch)
    said = queue.remove("j", end=True)
    assert said.data["outcome"] == "removed"
    removed = find("j")
    assert removed.state == "removed"
    conn = store.connect()
    try:
        session_id = store.get(conn, job.request_id).session_id
    finally:
        conn.close()
    assert session_id
    assert usage.finished == [{"run_id": job.request_id, "outcome": "removed",
                               "session_id": session_id}]
    assert removed.runs[-1]["usage_result"]["tokens"] == 1
    assert "usage_error" not in removed.runs[-1]


def test_a_usage_fault_at_the_remove_is_kept_and_the_job_is_removed(
        brief, tmp_path, monkeypatch):
    rotation_entry()
    usage = Watching(finish_fault=OSError("usage store unavailable"))
    launched(usage, brief, tmp_path, monkeypatch)
    queue.remove("j", end=True)
    removed = find("j")
    assert removed.state == "removed"
    assert removed.runs[-1]["usage_error"] == "usage store unavailable"
    assert "usage_result" not in removed.runs[-1]


def test_without_usage_the_remove_is_as_before(brief, tmp_path, monkeypatch):
    rotation_entry()
    usage = Watching()
    launched(usage, brief, tmp_path, monkeypatch)
    monkeypatch.setattr(usage_client, "api", lambda: None)
    queue.remove("j", end=True)
    removed = find("j")
    assert removed.state == "removed" and usage.finished == []
    assert "usage_result" not in removed.runs[-1]


def test_a_removed_runs_record_ends_once_in_usages_log(brief, tmp_path, monkeypatch):
    usage = Installed()
    monkeypatch.setattr(usage_client, "offers_labels", lambda api: api is usage)
    monkeypatch.setattr(round_step, "stage_build_api", lambda: None)
    home = tmp_path / "named-home"
    monkeypatch.setenv(CALLER_HOMES["claude"], str(home))
    from moxi import config

    config.set_value("usage", "usage_account", [
        {"id": "named", "name": "Named", "harness": "claude", "home": str(home)}],
        by="test")
    rotation_entry()
    usage.real.open_group(GROUP, 0.0)
    brief.write_text(ROUND_LINE + "Do the work.\n")
    job = launched(usage, brief, tmp_path, monkeypatch)
    queue.remove("j", end=True)
    removed = find("j")
    assert removed.state == "removed", removed.reason
    assert removed.runs[-1]["usage_result"]["run_id"] == job.request_id
    [run] = usage.real.group_usage_points(GROUP).runs
    assert run.run_id == job.request_id and run.ended_at is not None
    run_tick(usage)
    assert find("j").runs == removed.runs
