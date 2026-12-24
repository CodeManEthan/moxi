"""A job whose run failed for a reason not its work's fault goes back into the queue as the
same job: the causes, the outage words read only from the harness's own error, the wait
and its doubling, the bound and its spent notice, the caps read first, `queue release` of
a re-queued job, the fixer guard and `stage_jobs`' fields."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from moxi import exit as codes

from moxi_launcher import (api, brief as brief_result, notice_needs, queue, queue_store,
                           quota, requeue, round_step, store, tick)
from moxi_launcher.queue import QueueRefused
from test_tick import (HARNESS_A, HARNESS_B, Comms, Launcher, Usage, add, end_row, find,
                       launched, run_tick, write_brief_result, write_rotation,
                       write_run_log)

#: Each outage word: the harness's own error line with it, and a tool's output line
#: with the same words.
OUTAGES = [
    ("API Error: 500 {\"type\":\"error\",\"error\":{\"type\":\"api_error\"}}",
     "curl: (22) The requested URL returned error: 500"),
    ("API Error: 502 Bad Gateway", "nginx said 502 Bad Gateway to the test"),
    ("HTTP 503 Service Unavailable", "GET /health -> HTTP 503 Service Unavailable"),
    ("error: 504 Gateway Timeout", "the proxy gave 504 Gateway Timeout"),
    ("Internal Server Error", "Flask: 500 Internal Server Error on /api"),
    ("Service Unavailable", "the mock replied Service Unavailable"),
    ("Bad Gateway", "upstream: Bad Gateway"),
    ("API Error: Connection error.", "psql: connection error: no route"),
    ("Connection reset by peer", "curl: (56) Connection reset by peer"),
    ("stream error: stream disconnected before completion",
     "the websocket test: stream disconnected"),
]


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True})
    monkeypatch.setattr(tick, "claude_stable_prefix_supported", lambda: True)
    monkeypatch.setattr(notice_needs, "rounds_api", lambda: (None, "not here"))


@pytest.fixture
def usage():
    return Usage()


@pytest.fixture
def brief(tmp_path):
    path = tmp_path / "job.md"
    path.write_text("Do the work.\n")
    return path


def settings(monkeypatch, **values) -> None:
    found = {"queue.enabled": True, **{f"queue.{k}": v for k, v in values.items()}}
    monkeypatch.setattr(tick, "_settings", lambda: found)


def events(job, kind: str) -> list[queue_store.QueueEvent]:
    conn = store.connect()
    try:
        return [e for e in queue_store.events(conn, job.seq) if e.kind == kind]
    finally:
        conn.close()


def notices(job) -> list[queue_store.QueueEvent]:
    return events(job, "notice")


def lost_twice(usage, brief, tmp_path, *argv) -> tuple[queue_store.Job, datetime]:
    """An agent job `j`, lost on its first run and again on its second, settled at the
    returned time."""
    job = launched(usage, brief, tmp_path, *argv)
    end_row(job.request_id, lost=True)
    run_tick(usage)
    job = find("j")
    assert (job.state, len(job.runs)) == ("running", 2)
    end_row(job.request_id, lost=True)
    at = datetime.now(timezone.utc)
    run_tick(usage, at=at)
    return find("j"), at


# -- the outage words ----------------------------------------------------------------------


@pytest.mark.parametrize(("harness", "tool"), OUTAGES)
def test_each_outage_word_is_read_from_the_harness_error_line_only(
        harness, tool, tmp_path):
    rid = "r-" + str(abs(hash(harness)))
    write_run_log(rid, harness + "\n")
    found = brief_result.from_end(rid, argv=("x",), status=1, signal=None)
    assert (found.error, found.outage, found.rate_limited) == (harness, True, False)
    for line in (tool, json.dumps({"type": "user", "message": {"content": [
            {"type": "tool_result", "content": harness}]}})):
        write_run_log(rid, line + "\n")
        found = brief_result.from_end(rid, argv=("x",), status=1, signal=None)
        assert not found.outage and found.error == "exit 1", line


#: A tool's line that starts with a status number but no `http` or `error:` prefix.
BARE_NUMBERS = [
    "500 passed in 3.21s",
    "500 files changed, 2 insertions(+)",
    "502 tests collected",
    "503",
]


@pytest.mark.parametrize("line", BARE_NUMBERS)
def test_a_status_number_with_no_prefix_ending_a_failed_log_is_no_outage(
        line, usage, brief, tmp_path):
    job = launched(usage, brief, tmp_path)
    write_run_log(job.request_id, "running the tests\n" + line + "\n")
    end_row(job.request_id, 1)
    run_tick(usage)
    job = find("j")
    assert (job.state, job.reason) == ("failed", "exit 1")
    assert "requeued" not in job.runs[0]["end"]
    assert requeue.REQUEUES not in job.settings
    assert not brief_result.is_outage(line)


def test_an_overload_is_a_rate_limit_and_no_outage():
    assert brief_result.is_rate_limited("503 Service Unavailable: overloaded")
    assert not brief_result.is_outage("503 Service Unavailable: overloaded")
    assert not brief_result.is_outage(None) and not brief_result.is_outage("")


def test_an_outage_is_requeued_and_the_same_words_from_a_tool_fail_it(
        usage, brief, tmp_path):
    job = launched(usage, brief, tmp_path)
    write_run_log(job.request_id, "API Error: 503 Service Unavailable\n")
    end_row(job.request_id, 1)
    run_tick(usage)
    job = find("j")
    # The same tick walks it, so its reason is already its hold.
    assert job.state == "waiting" and job.reason.startswith(requeue.REQUEUED_UNTIL)
    assert job.runs[0]["end"]["requeued"] == "outage"
    assert job.settings[requeue.REQUEUES] == 1
    add(brief, tmp_path, "--id", "k")
    conn = store.connect()
    try:
        queue_store.update(conn, job.seq, state="removed")
    finally:
        conn.close()
    run_tick(usage)
    other = find("k")
    tool = json.dumps({"type": "user", "message": {"content": [
        {"type": "tool_result", "content": "API Error: 503 Service Unavailable"}]}})
    write_run_log(other.request_id, tool + "\n")
    end_row(other.request_id, 1)
    run_tick(usage)
    assert (find("k").state, find("k").reason) == ("failed", "exit 1")
    assert requeue.REQUEUES not in find("k").settings


# -- a lost run, the wait and the chain ----------------------------------------------------


def test_a_second_lost_run_is_requeued_in_place_with_its_waiters(usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 2))
    add(brief, tmp_path, "--id", "j", "--notify", "lead")
    add(brief, tmp_path, "--id", "w", "--after", "j")
    run_tick(usage)
    job = find("j")
    seq, rank = job.seq, job.job_id
    end_row(job.request_id, lost=True)
    run_tick(usage)
    end_row(find("j").request_id, lost=True)
    at = datetime.now(timezone.utc)
    comms = Comms()
    run_tick(usage, comms=comms, at=at)
    job = find("j")
    assert (job.state, job.seq, job.job_id) == ("waiting", seq, rank)
    assert (len(job.runs), job.runs[-1]["end"]["outcome"]) == (2, "lost")
    assert job.settings[requeue.REQUEUE_AT] == store.stamp(at + timedelta(seconds=300))
    [event] = events(job, requeue.EVENT)
    assert (event.detail["cause"], event.detail["n"], event.detail["max"]) == ("lost", 1, 3)
    assert event.detail["not_before"] == job.settings[requeue.REQUEUE_AT]
    assert "re-queue 1 of 3" in queue_store.event_line(event)
    assert find("w").state == "waiting" and "after j" in (find("w").reason or "")
    assert not comms.sent, "a re-queue tells no one"
    [said] = [n for n in notices(job) if "re-queued" in n.detail["text"]]
    assert said.detail[queue_store.NEEDS] is queue_store.NEEDS_NOTHING
    run_tick(usage, at=at + timedelta(seconds=60))
    held = find("j")
    assert held.state == "waiting"
    assert held.reason.startswith(f"{requeue.REQUEUED_UNTIL} ")
    run_tick(usage, at=at + timedelta(seconds=300))
    assert (find("j").state, len(find("j").runs)) == ("running", 3)


def test_the_wait_doubles_and_the_fourth_lost_run_fails_told_its_count(
        usage, brief, tmp_path):
    job, at = lost_twice(usage, brief, tmp_path)
    waits = [300]
    for n in (2, 3):
        at += timedelta(seconds=waits[-1])
        run_tick(usage, at=at)
        job = find("j")
        assert job.state == "running", (n, job.reason)
        end_row(job.request_id, lost=True)
        run_tick(usage, at=at)
        job = find("j")
        waits.append(waits[-1] * 2)
        assert (job.state, job.settings[requeue.REQUEUES]) == ("waiting", n)
        assert job.settings[requeue.REQUEUE_AT] == store.stamp(
            at + timedelta(seconds=waits[-1]))
    at += timedelta(seconds=waits[-1])
    run_tick(usage, at=at)
    end_row(find("j").request_id, lost=True)
    comms = Comms()
    run_tick(usage, comms=comms, at=at)
    job = find("j")
    assert (job.state, job.reason) == ("failed", "lost")
    [told] = [text for _, _, text in comms.sent if "failed (lost" in text]
    assert "(re-queued 3 times)" in told
    # Its submitter named itself (`--notify lead`), so a lead, the tender copied.
    assert notices(job)[-1].detail[queue_store.NEEDS] == queue_store.NEEDS_LEAD


def test_requeue_max_zero_fails_as_before(usage, brief, tmp_path, monkeypatch):
    settings(monkeypatch, requeue_max=0)
    job, _ = lost_twice(usage, brief, tmp_path)
    assert (job.state, job.reason) == ("failed", "lost")
    assert not events(job, requeue.EVENT)


def test_the_wait_is_read_from_its_key_and_capped_at_an_hour(monkeypatch):
    job = SimpleNamespace(settings={requeue.REQUEUES: 2})
    at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    found = requeue.decide(job, requeue.LOST,
                           {"queue.requeue_wait_s": 1000, "queue.requeue_max": 5}, at=at)
    assert (found.n, found.not_before) == (3, at + timedelta(seconds=3600))
    assert requeue.requeue_wait_s({"queue.requeue_wait_s": 5}) == 60
    assert requeue.requeue_max({"queue.requeue_max": 99}) == 20
    assert requeue.requeue_max({"queue.requeue_max": "x"}) == 3
    assert requeue.count(SimpleNamespace(settings={})) == 0


# -- release ------------------------------------------------------------------------------


def test_release_starts_a_requeued_job_at_the_next_tick_and_refuses_another_wait(
        usage, brief, tmp_path):
    job, at = lost_twice(usage, brief, tmp_path)
    assert job.settings.get(requeue.REQUEUE_AT)
    add(brief, tmp_path, "--id", "other")
    with pytest.raises(QueueRefused) as refused:
        queue.release("other")
    assert refused.value.code == "not-held"
    said = queue.release("j")
    assert "re-queue wait cleared" in said.lines[0]
    assert requeue.REQUEUE_AT not in find("j").settings
    run_tick(usage, at=at + timedelta(seconds=1))
    assert find("j").state == "running"


# -- the other causes ---------------------------------------------------------------------


def test_a_quota_card_is_requeued_with_no_count_and_no_time(usage, brief, tmp_path):
    job = launched(usage, brief, tmp_path)
    at = datetime.now(timezone.utc)
    conn = store.connect()
    try:
        queue_store.add_event(conn, job, quota.EVENT, quota.detail(
            harness=HARNESS_A, usage_account=job.runs[0].get("usage_account"), entry="a1",
            room_at=(at + timedelta(hours=1)).timestamp(), seen_at=store.stamp(at),
            slot="3", request_id=job.request_id, card_text="Individual quota reached"))
    finally:
        conn.close()
    end_row(job.request_id, 1)
    run_tick(usage, at=at)
    job = find("j")
    assert job.state == "waiting" and job.runs[0]["end"]["requeued"] == quota.REASON
    [ended] = [e for e in events(job, "ended") if e.detail["state"] == "waiting"]
    assert ended.detail["cause"] == quota.REASON
    assert requeue.REQUEUES not in job.settings and requeue.REQUEUE_AT not in job.settings
    row = row_of("j")
    assert (row["requeued"], row["requeues"], row["requeue_at"]) == (True, 0, None)
    [event] = events(job, requeue.EVENT)
    assert event.detail["not_before"] is None
    assert "not counted" in queue_store.event_line(event)


def test_a_rate_limit_past_its_retries_is_requeued_and_its_next_run_retries_afresh(
        usage, brief, tmp_path):
    write_rotation(("c1", HARNESS_B, 1))
    add(brief, tmp_path, "--id", "j", "--harness", HARNESS_B)
    launcher = Launcher(argv=("moxi", "comms", "codex", "--headless"))
    now = datetime.now(timezone.utc)
    run_tick(usage, launcher, at=now)
    for _ in range(6):
        job = find("j")
        assert job.state == "running", job.reason
        write_brief_result(job.request_id, "error", "HTTP 429 Too Many Requests")
        end_row(job.request_id, 0)
        run_tick(usage, launcher, at=now)
        now += timedelta(seconds=900)
        run_tick(usage, launcher, at=now)
    job = find("j")
    assert job.runs[5]["end"]["requeued"] == "rate-limited"
    assert job.state == "running" and len(job.runs) == 7
    write_brief_result(job.request_id, "error", "HTTP 429 Too Many Requests")
    end_row(job.request_id, 0)
    run_tick(usage, launcher, at=now)
    job = find("j")
    assert job.state == "waiting" and job.reason.startswith("backoff c1 until ")
    assert [e.detail["attempt"] for e in events(job, "retry")][-1] == 1


def command_job(tmp_path, job_id: str, *, step: bool) -> queue_store.Job:
    """A command job `job_id` put running with one run, carrying a round step when
    `step`."""
    work_dir = tmp_path / "work" / job_id
    work_dir.mkdir(parents=True, exist_ok=True)
    queue.add(queue.Asked(command=True, argv=(sys.executable, "-c", "pass"),
                          job_id=job_id, cwd=str(work_dir), caller_cwd=str(tmp_path)))
    job = find(job_id)
    extra = ({round_step.ROUND_STEP: {"round": "p/r", "stage": "B1", "step": "land"}}
             if step else {})
    conn = store.connect()
    try:
        return queue_store.update(conn, job.seq, state="running",
                                  runs=[{"n": 1, "request_id": f"rq-{job_id}"}],
                                  settings={**job.settings, **extra})
    finally:
        conn.close()


def settled(job, end) -> queue_store.Job:
    conn = store.connect()
    try:
        return tick.settle(conn, job, None, end, room_api=None, result_api=None,
                           line_api=None)
    finally:
        conn.close()


@pytest.mark.parametrize(("end", "step", "state", "reason"), [
    ({"lost": True, "cause": "waiter-gone"}, False, "waiting", "requeued lost"),
    ({"status": codes.TEMPFAIL}, True, "waiting", "requeued tempfail"),
    ({"status": codes.TEMPFAIL}, False, "failed", f"exit {codes.TEMPFAIL}"),
    ({"status": 1}, True, "failed", "exit 1"),
    ({"lost": True, "cause": "memory"}, False, "failed", "lost"),
])
def test_a_command_job_is_requeued_lost_or_at_a_round_steps_exit_75(
        tmp_path, end, step, state, reason):
    new = settled(command_job(tmp_path, "c", step=step), end)
    assert (new.state, new.reason) == (state, reason)


# -- what is never re-queued --------------------------------------------------------------


def fix_brief(tmp_path):
    path = tmp_path / "fix.md"
    round_name = "proj/fix"
    path.write_text(f"Brief for round {round_name}, stage B1, role fix; lead planner; "
                    f"round folder {tmp_path / 'round'}.\n\nDo the work.\n",
                    encoding="utf-8")
    return path


def test_a_fix_job_at_its_session_cap_is_not_requeued(usage, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    job = add(fix_brief(tmp_path), tmp_path, "--id", "fx")
    runs = [{"n": n, "request_id": f"rf-{n}", "end": {"outcome": "lost"}}
            for n in range(1, tick.FIX_SESSIONS)]
    runs.append({"n": tick.FIX_SESSIONS, "request_id": "rf-last"})
    conn = store.connect()
    try:
        job = queue_store.update(conn, job.seq, state="running", runs=runs)
    finally:
        conn.close()
    new = settled(job, {"lost": True})
    assert (new.state, new.reason) == ("failed", "session-cap")


def test_a_requeued_fix_job_refuses_a_second_fixer_naming_replace(usage, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    job = add(fix_brief(tmp_path), tmp_path, "--id", "fx")
    conn = store.connect()
    try:
        job = queue_store.update(conn, job.seq, state="running", runs=[
            {"n": 1, "request_id": "rf-1", "end": {"outcome": "lost"}},
            {"n": 2, "request_id": "rf-2"}])
    finally:
        conn.close()
    assert settled(job, {"lost": True}).reason == "requeued lost"
    second = tmp_path / "fix-2.md"
    second.write_text(fix_brief(tmp_path).read_text(encoding="utf-8") + "More.\n")
    work_dir = tmp_path / "work" / "fx2"
    work_dir.mkdir(parents=True)
    with pytest.raises(QueueRefused) as refused:
        queue.add(queue.Asked(brief_file=str(second), cwd=str(work_dir),
                              caller_cwd=str(tmp_path), job_id="fx2"))
    assert refused.value.code == "fixer-in-queue"
    assert "moxi launcher queue replace fx" in refused.value.hint


# -- classes and reads --------------------------------------------------------------------


class Lines:
    def __init__(self, said):
        self.said = said

    def next_line(self, name, stage):
        return self.said


@pytest.mark.parametrize(("said", "needs"), [
    ({"needs": "lead", "step": "fix", "line": "next: fix"}, queue_store.NEEDS_LEAD),
    ({"needs": "operator", "step": "rule", "line": "next: rule"}, queue_store.NEEDS_LEAD),
    ({"needs": "none", "step": "build", "line": "next: carried"}, queue_store.NEEDS_LEAD),
    ({"needs": "none", "step": "check", "line": "next: check"}, queue_store.NEEDS_TENDER),
])
def test_a_round_jobs_spent_failure_needs_the_tender_and_a_lead_when_rounds_says(
        said, needs):
    job = SimpleNamespace(settings={round_step.ROUND_STEP: {
        "round": "p/r", "stage": "B1", "step": "build"}}, is_command=False, notify=["lead"])
    found = notice_needs.ended(job, "failed", "lost", api=Lines(said))
    assert (found.needs, found.line) == (needs, said["line"])
    assert notice_needs.ended(job, "failed", "lost", api=None).needs == \
        queue_store.NEEDS_TENDER
    assert notice_needs.ended(job, "failed", "exit 1", api=Lines(said)).needs == \
        queue_store.NEEDS_LEAD


def test_stage_jobs_rows_carry_reason_and_requeues(usage, brief, tmp_path):
    lost_twice(usage, brief, tmp_path)
    [row] = [r for r in api.stage_jobs("2000-01-01T00:00:00Z") if r["job_id"] == "j"]
    assert row["reason"].startswith(requeue.REQUEUED_UNTIL) and row["requeues"] == 1
    add(brief, tmp_path, "--id", "k")
    [other] = [r for r in api.stage_jobs("2000-01-01T00:00:00Z") if r["job_id"] == "k"]
    assert other["requeues"] == 0


def row_of(job_id: str) -> dict:
    [row] = [r for r in api.stage_jobs("2000-01-01T00:00:00Z") if r["job_id"] == job_id]
    return row


def test_stage_jobs_rows_say_a_job_waits_requeued_and_until_when(usage, brief, tmp_path):
    job, at = lost_twice(usage, brief, tmp_path)
    row = row_of("j")
    assert row["requeued"] is True
    assert row["requeue_at"] == job.settings[requeue.REQUEUE_AT]
    add(brief, tmp_path, "--id", "k")
    assert (row_of("k")["requeued"], row_of("k")["requeue_at"]) == (False, None)
    queue.release("j")
    assert (row_of("j")["requeued"], row_of("j")["requeue_at"]) == (True, None)
    run_tick(usage, at=at + timedelta(seconds=1))
    assert find("j").state == "running"
    assert (row_of("j")["requeued"], row_of("j")["requeue_at"]) == (False, None)


def test_a_requeued_job_taken_out_has_no_requeue_time(usage, brief, tmp_path):
    lost_twice(usage, brief, tmp_path)
    queue.remove("j")
    row = row_of("j")
    assert row["state"] == "removed"
    assert (row["requeued"], row["requeue_at"]) == (False, None)
