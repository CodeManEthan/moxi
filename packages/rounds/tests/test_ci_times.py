"""The CI run timings: each attempt's own jobs, the carried ones left out, the read through
a stand-in for gh, and the cache that keeps only runs read whole."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from moxi_rounds import ci, ci_times

T0 = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


def at(minutes: float) -> str:
    return ci_times.iso(T0 + timedelta(minutes=minutes))


def job(attempt: int, created: float, started: float | None, ended: float | None) -> dict:
    return {"run_attempt": attempt, "created_at": at(created),
            "started_at": None if started is None else at(started),
            "completed_at": None if ended is None else at(ended),
            "status": "completed" if ended is not None else "in_progress"}


class Fetch:
    """A stand-in for gh: the jobs of each run, a run that fails, and every run asked."""

    def __init__(self, jobs: dict, failing: tuple = ()):
        self.jobs, self.failing, self.asked = jobs, failing, []

    def __call__(self, run, *, cwd, slug):
        self.asked.append(run)
        if run in self.failing:
            raise ci.ReadFailed(["gh", "api"], "exited 1: HTTP 502")
        return self.jobs[run]


def test_an_attempts_wait_and_length_are_its_own_jobs():
    found = ci_times.attempts_of("7", [job(1, 0, 2, 20), job(1, 1, 11, 30)])
    assert [(one.attempt, one.created, one.length_s, one.waits_s) for one in found] == [
        (1, T0, 30 * 60.0, (120.0, 600.0))]


def test_a_job_a_rerun_carried_from_an_earlier_attempt_is_left_out():
    jobs = [job(1, 0, 1, 20), job(1, 0, 1, 25),
            # the rerun's attempt 2 lists the job it did not run with its old times
            job(2, 40, 1, 20), job(2, 40, 45, 60)]
    found = ci_times.attempts_of("7", jobs)
    assert [(one.attempt, one.waits_s, one.length_s) for one in found] == [
        (1, (60.0, 60.0), 25 * 60.0), (2, (300.0,), 20 * 60.0)]


def test_an_attempt_with_a_job_still_running_has_no_length_and_unstarted_jobs_no_wait():
    found = ci_times.attempts_of("7", [job(1, 0, 2, 20), job(1, 0, None, None)])
    assert found[0].length_s is None and found[0].waits_s == (120.0,)
    assert not ci_times.is_complete([job(1, 0, 2, 20), job(1, 0, None, None)])


def test_the_read_names_the_repository_the_ci_commands_name_or_lets_gh_fill_it():
    assert ci_times.jobs_argv("42") == [
        "gh", "api", "--paginate",
        "repos/{owner}/{repo}/actions/runs/42/jobs?filter=all&per_page=50"]
    assert ci_times.jobs_argv("42", "o/r") == [
        "gh", "api", "--paginate",
        "repos/o/r/actions/runs/42/jobs?filter=all&per_page=50"]
    assert ci_times.jobs_argv("42", "ghe.example.com/o/r") == [
        "gh", "api", "--hostname", "ghe.example.com", "--paginate",
        "repos/o/r/actions/runs/42/jobs?filter=all&per_page=50"]


def test_every_page_gh_prints_is_read():
    pages = (json.dumps({"total_count": 3, "jobs": [{"id": 1}, {"id": 2}]})
             + json.dumps({"total_count": 3, "jobs": [{"id": 3}]}) + "\n")
    assert ci_times.parse_pages is ci.parse_job_pages
    assert [one["id"] for one in ci_times.parse_pages(pages)] == [1, 2, 3]


def test_a_run_read_whole_is_cached_and_not_read_again():
    fetch = Fetch({"1": [job(1, 0, 2, 20)]})
    first = ci_times.read("proj-a", ["1"], cwd=None, fetch=fetch)
    again = ci_times.read("proj-a", ["1"], cwd=None, fetch=fetch)
    assert fetch.asked == ["1"]
    assert first.attempts == again.attempts
    line = json.loads(ci_times.cache_file("proj-a").read_text().splitlines()[0])
    assert line["run"] == "1" and line["attempts"][0]["waits_s"] == [120.0]


def test_a_run_not_complete_is_not_cached_and_is_read_again():
    fetch = Fetch({"1": [job(1, 0, 2, 20), job(1, 0, None, None)]})
    found = ci_times.read("proj-a", ["1"], cwd=None, fetch=fetch)
    ci_times.read("proj-a", ["1"], cwd=None, fetch=fetch)
    assert fetch.asked == ["1", "1"]
    assert found.attempts["1"][0].waits_s == (120.0,)
    assert not ci_times.cache_file("proj-a").exists()


def test_a_failed_read_writes_nothing_and_is_named():
    fetch = Fetch({"2": [job(1, 0, 2, 20)]}, failing=("1",))
    found = ci_times.read("proj-a", ["1", "2"], cwd=None, fetch=fetch)
    assert found.unread == {"1": "exited 1: HTTP 502"}
    assert set(ci_times.cached("proj-a")) == {"2"}


def test_at_most_the_runs_asked_are_read_and_the_rest_wait():
    fetch = Fetch({run: [job(1, 0, 2, 20)] for run in "123"})
    told = []
    found = ci_times.read("proj-a", ["3", "2", "1"], cwd=None, fetch=fetch, most=2,
                          on_reading=told.append)
    assert sorted(fetch.asked) == ["2", "3"] and told == [2]
    assert found.unread == {"1": "not read yet"}


def test_a_run_the_lander_reran_after_it_was_cached_is_read_again():
    fetch = Fetch({"1": [job(1, 0, 2, 20)]})
    ci_times.read("proj-a", ["1"], cwd=None, fetch=fetch,
                  clock=lambda: T0.timestamp())
    fetch.jobs["1"] = [job(1, 0, 2, 20), job(2, 60, 62, 80)]
    rerun = {"event": "run", "kind": "rerun", "runs": ["1"], "at": at(30)}
    found = ci_times.read("proj-a", ["1"], cwd=None, fetch=fetch, events=[rerun])
    assert fetch.asked == ["1", "1"]
    assert [one.attempt for one in found.attempts["1"]] == [1, 2]
    assert [one.attempt for one in ci_times.read(
        "proj-a", ["1"], cwd=None, fetch=fetch, events=[rerun]).attempts["1"]] == [1, 2]
    assert fetch.asked == ["1", "1"]


def test_a_cache_past_its_size_keeps_the_recent_runs_only(monkeypatch):
    now = T0 + timedelta(days=40)
    old = Fetch({"1": [job(1, 0, 2, 20)]})
    ci_times.read("proj-a", ["1"], cwd=None, fetch=old)
    monkeypatch.setattr(ci_times, "ROLL_MIB", 0)
    new = {"run": "2", "read_at": ci_times.iso(now),
           "attempts": [{"attempt": 1, "created": ci_times.iso(now), "length_s": 1.0,
                         "waits_s": [1.0]}]}
    ci_times.write("proj-a", [new], now=now)
    assert set(ci_times.cached("proj-a")) == {"2"}
