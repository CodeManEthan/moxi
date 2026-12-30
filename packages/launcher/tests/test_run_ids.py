"""Which of a queue job's runs are agent runs in the read of a stage's jobs: a run that
ended at its launch before its harness started is marked so, and left out."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from moxi_launcher import api, catalog, queue_store, tick, usage_client
from test_tick import (  # noqa: F401 -- the fixtures are used by name
    HARNESS_A, Launcher, add, brief, find, quiet, run_tick, usage, write_rotation)

SINCE = "2000-01-01T00:00:00Z"


def run_ids(job_id: str) -> list[str]:
    [row] = [row for row in api.stage_jobs(SINCE) if row["job_id"] == job_id]
    return row["run_ids"]


def failing(*, pid=None):
    """A launch that writes its row and fails, after its harness started when `pid` is
    given."""
    launcher = Launcher()

    def launch(request, *, env=None):
        launcher(request, env=env)
        return SimpleNamespace(state="failed", target="slot", reason="no-ready",
                               duplicate=False, pid=pid,
                               line=f"launch {request.request_id} failed")
    return launch


def refused(request, *, env=None):
    raise catalog.Refused(None, "the folder is not trusted", "trust it")


@pytest.mark.parametrize("launch", [refused, failing()], ids=["refused", "not-started"])
def test_a_launch_that_failed_before_its_harness_started_is_no_agent_run(
        usage, brief, tmp_path, launch):
    write_rotation(("a1", HARNESS_A, 1))
    add(brief, tmp_path, "--id", "j")
    run_tick(usage, launch)
    job = find("j")
    assert job.state == "failed"
    assert job.runs[-1][queue_store.NEVER_STARTED] is True
    assert run_ids("j") == []


def test_a_fault_at_usages_begin_is_no_agent_run(usage, brief, tmp_path, monkeypatch):
    write_rotation(("a1", HARNESS_A, 1))
    add(brief, tmp_path, "--id", "j")
    selected = usage_client.Selected("acct", HARNESS_A, None, None, "/accounts/a", "s")
    monkeypatch.setattr(tick._Tick, "_usage_selection",
                        lambda self, choice, seed: selected)

    def begin(*args, **kwargs):
        raise OSError("usage store unavailable")

    monkeypatch.setattr(usage_client, "begin", begin)
    launcher = Launcher()
    run_tick(usage, launcher)
    job = find("j")
    assert (job.state, job.reason) == ("failed", "usage-begin")
    assert launcher.requests == []
    assert job.runs[-1][queue_store.NEVER_STARTED] is True
    assert run_ids("j") == []


def test_a_session_that_started_and_failed_at_once_is_an_agent_run(
        usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    add(brief, tmp_path, "--id", "j")
    run_tick(usage, failing(pid=4321))
    job = find("j")
    assert job.state == "failed"
    assert queue_store.NEVER_STARTED not in job.runs[-1]
    assert run_ids("j") == [job.runs[-1]["request_id"]]


def test_a_launched_run_is_an_agent_run(usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    add(brief, tmp_path, "--id", "j")
    run_tick(usage)
    job = find("j")
    assert job.state == "running"
    assert queue_store.NEVER_STARTED not in job.runs[-1]
    assert run_ids("j") == [job.request_id]
