"""A queued Claude run with only a synthetic API error is not counted as done."""

from __future__ import annotations

import dataclasses
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from moxi import times

from moxi_launcher import brief as brief_result
from moxi_launcher import joiner, queue, queue_store, store, tick
from test_tick import (Comms, Launcher, Usage, add, find, run_tick, write_brief_result,
                       write_rotation)

ERROR = "Credit balance is too low"
FLAGS = {
    "failedResponseHadNoToolCall": True,
    "isApiErrorMessage": True,
    "resendCannotCure": True,
}


@pytest.fixture
def sessions():
    found = joiner.sessions_api()
    if found is None:
        pytest.skip("sessions is not installed here")
    return found


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True})
    monkeypatch.setattr(tick, "claude_stable_prefix_supported", lambda: True)


@pytest.fixture
def usage():
    return Usage()


@pytest.fixture
def brief(tmp_path):
    path = tmp_path / "job.md"
    path.write_text("Do the work.\n")
    return path


def _row_home(request_id: str, tmp_path):
    conn = store.connect()
    try:
        conn.execute(
            "UPDATE launches SET base_env_json = ? WHERE request_id = ?",
            (json.dumps({"CLAUDE_CONFIG_DIR": str(tmp_path / "cfg"),
                         "HOME": str(tmp_path)}), request_id))
        conn.commit()
        return store.get(conn, request_id)
    finally:
        conn.close()


def _transcript(sessions, tmp_path, session_id: str, *, error: bool = True,
                real_before: bool = False, real_after: bool = False):
    made = sessions.testing.ClaudeTranscript(
        tmp_path / "cfg" / "projects", session_id=session_id)
    made.user("Do the work")
    if real_before:
        made.assistant("Started")
    synthetic = made.synthetic()
    synthetic.text(ERROR if error else "No response requested.",
                   **(FLAGS if error else {}))
    if real_after:
        made.assistant("Recovered")
    made.write()
    return made


def _start(usage, brief, tmp_path, launcher=None):
    write_rotation(("a1", "claude", 1))
    add(brief, tmp_path, "--id", "j", "--harness", "claude", "--notify", "lead")
    launcher = launcher or Launcher()
    run_tick(usage, launcher)
    job = find("j")
    assert job.state == "running"
    row = _row_home(job.request_id, tmp_path)
    return launcher, job, row


def _settle(job, row, usage, at, *, status=0, slot=False):
    conn = store.connect()
    try:
        return tick.settle(
            conn, job, row,
            {"status": status, "signal": None, "slot": slot, "at": store.stamp(at)},
            room_api=usage, at=at)
    finally:
        conn.close()


def _events(job):
    conn = store.connect()
    try:
        return queue_store.events(conn, job.seq)
    finally:
        conn.close()


def _with_account(job, *, source, account="account-1"):
    runs = [dict(run) for run in job.runs]
    runs[-1].update(usage_account=account, account_source=source)
    conn = store.connect()
    try:
        return queue_store.update(conn, job.seq, runs=runs)
    finally:
        conn.close()


def _with_settings(row, tmp_path, content):
    path = tmp_path / "run-settings.json"
    path.write_text(json.dumps(content))
    return dataclasses.replace(
        row, argv_json=json.dumps(["claude", "--settings", str(path)]))


class ResetUsage(Usage):
    def __init__(self, reset_at):
        super().__init__()
        self.reset_at = reset_at

    def room(self, harness, rule, *, usage_account=None):
        self.asked_accounts.append(usage_account)
        if any(mark.get("percent") == 100 for mark in rule.get("marks", [])):
            return {"reason": "at-mark", "room_at": self.reset_at}
        return super().room(harness, rule, usage_account=usage_account)


def test_the_reader_returns_the_newest_synthetic_api_error(sessions, tmp_path):
    conn = store.connect(tmp_path / "launcher.db")
    try:
        store.insert(
            conn, request_id="r1", by="test", harness="claude", target="slot",
            cwd=str(tmp_path), values={}, argv=["claude"], env={}, posture="go",
            session_id="session-1",
            base_env={"CLAUDE_CONFIG_DIR": str(tmp_path / "cfg"),
                      "HOME": str(tmp_path)})
        row = store.get(conn, "r1")
    finally:
        conn.close()
    made = _transcript(sessions, tmp_path, "session-1")
    made.synthetic().text("You've hit your weekly limit", **FLAGS)
    made.write()

    assert brief_result.synthetic_only(
        "claude", "session-1", row, sessions=sessions) == brief_result.Synthetic(
            "You've hit your weekly limit", 2)


@pytest.mark.parametrize(("real_before", "real_after"), [(True, False), (False, True)])
def test_a_real_model_request_keeps_the_existing_outcome(
        sessions, tmp_path, real_before, real_after):
    conn = store.connect(tmp_path / "launcher.db")
    try:
        store.insert(
            conn, request_id="r1", by="test", harness="claude", target="slot",
            cwd=str(tmp_path), values={}, argv=["claude"], env={}, posture="go",
            session_id="session-1",
            base_env={"CLAUDE_CONFIG_DIR": str(tmp_path / "cfg"),
                      "HOME": str(tmp_path)})
        row = store.get(conn, "r1")
    finally:
        conn.close()
    _transcript(sessions, tmp_path, "session-1", real_before=real_before,
                real_after=real_after)

    assert brief_result.synthetic_only(
        "claude", "session-1", row, sessions=sessions) is None


def _fork_row(tmp_path, *, launched: float | None):
    """A fork launch's row whose harness started at `launched` (None: not recorded)."""
    conn = store.connect(tmp_path / "launcher.db")
    try:
        store.insert(
            conn, request_id="r1", by="test", harness="claude", target="slot",
            cwd=str(tmp_path), values={}, argv=["claude"], env={}, posture="go",
            session_id="session-1", fork_of="parent-session",
            base_env={"CLAUDE_CONFIG_DIR": str(tmp_path / "cfg"),
                      "HOME": str(tmp_path)})
        if launched is not None:
            store.set_facts(conn, "r1", pid=4321, pid_started=launched)
        return store.get(conn, "r1")
    finally:
        conn.close()


def _forked_transcript(sessions, tmp_path, launched: float):
    """A fork's transcript: the forked session's prompt and three real replies, dated
    before `launched`, then the run's own prompt, an hour later."""
    made = sessions.testing.ClaudeTranscript(
        tmp_path / "cfg" / "projects", session_id="session-1", start=launched - 600)
    for words in ("First", "Second", "Third"):
        made.user(f"{words} step")
        made.assistant(f"{words} done")
    made.clock = launched + 3600
    made.user("Do the work")
    return made


def _undated(made) -> None:
    """Take the date off the transcript's newest line."""
    line = json.loads(made.lines[-1])
    del line["timestamp"]
    made.lines[-1] = json.dumps(line)


def test_a_fork_with_only_api_errors_after_its_launch_is_told_as_synthetic(
        sessions, tmp_path):
    launched = 1793354400.0
    row = _fork_row(tmp_path, launched=launched)
    made = _forked_transcript(sessions, tmp_path, launched)
    made.synthetic().text(ERROR, **FLAGS)
    made.write()

    assert brief_result.synthetic_only(
        "claude", "session-1", row, sessions=sessions) == brief_result.Synthetic(ERROR, 1)


@pytest.mark.parametrize("undated", [False, True])
def test_a_fork_with_a_real_reply_after_its_launch_keeps_the_existing_outcome(
        sessions, tmp_path, undated):
    launched = 1793354400.0
    row = _fork_row(tmp_path, launched=launched)
    made = _forked_transcript(sessions, tmp_path, launched)
    made.synthetic().text(ERROR, **FLAGS)
    made.assistant("Recovered")
    if undated:
        _undated(made)
    made.write()

    assert brief_result.synthetic_only(
        "claude", "session-1", row, sessions=sessions) is None


def test_an_undated_real_record_of_a_fork_keeps_the_existing_outcome(sessions, tmp_path):
    launched = 1793354400.0
    row = _fork_row(tmp_path, launched=launched)
    made = sessions.testing.ClaudeTranscript(
        tmp_path / "cfg" / "projects", session_id="session-1", start=launched - 600)
    made.user("First step")
    made.assistant("First done")
    _undated(made)
    made.clock = launched + 3600
    made.user("Do the work")
    made.synthetic().text(ERROR, **FLAGS)
    made.write()

    assert brief_result.synthetic_only(
        "claude", "session-1", row, sessions=sessions) is None


def test_a_fork_whose_row_holds_no_start_time_keeps_the_existing_outcome(
        sessions, tmp_path):
    launched = 1793354400.0
    row = _fork_row(tmp_path, launched=None)
    made = _forked_transcript(sessions, tmp_path, launched)
    made.synthetic().text(ERROR, **FLAGS)
    made.write()

    assert row.pid_started is None
    assert brief_result.synthetic_only(
        "claude", "session-1", row, sessions=sessions) is None


def test_an_unproved_synthetic_error_keeps_the_existing_outcome(sessions, tmp_path):
    conn = store.connect(tmp_path / "launcher.db")
    try:
        store.insert(
            conn, request_id="r1", by="test", harness="claude", target="slot",
            cwd=str(tmp_path), values={}, argv=["claude"], env={}, posture="go",
            session_id="session-1",
            base_env={"CLAUDE_CONFIG_DIR": str(tmp_path / "cfg"),
                      "HOME": str(tmp_path)})
        row = store.get(conn, "r1")
    finally:
        conn.close()
    _transcript(sessions, tmp_path, "session-1", error=False)

    assert brief_result.synthetic_only(
        "claude", "session-1", row, sessions=sessions) is None
    assert brief_result.synthetic_only(
        "claude", None, row, sessions=sessions) is None
    assert brief_result.synthetic_only(
        "claude", "session-1", row, sessions=None) is None
    assert brief_result.synthetic_only(
        "claude", "missing", row, sessions=sessions) is None

    class Limited:
        def find(self, harness, session_id, *, root=None):
            return SimpleNamespace(hits=(SimpleNamespace(
                compressed=False, source=SimpleNamespace(agent_id=None)),))

        def last_request(self, source):
            return SimpleNamespace(request=None, ended="limit")

        def records_back(self, source, *, kinds=None):
            return [SimpleNamespace(
                agent_id=None, role="assistant", synthetic=True, flags=FLAGS,
                time=1.0, text=ERROR)]

    assert brief_result.synthetic_only(
        "claude", "session-1", row, sessions=Limited()) is None


@pytest.mark.parametrize(("compressed", "agent_id"), [
    (True, None),
    (False, "subagent-1"),
])
def test_compressed_and_subagent_hits_are_skipped(
        tmp_path, compressed, agent_id):
    conn = store.connect(tmp_path / "launcher.db")
    try:
        store.insert(
            conn, request_id="r1", by="test", harness="claude", target="slot",
            cwd=str(tmp_path), values={}, argv=["claude"], env={}, posture="go",
            session_id="session-1",
            base_env={"CLAUDE_CONFIG_DIR": str(tmp_path / "cfg"),
                      "HOME": str(tmp_path)})
        row = store.get(conn, "r1")
    finally:
        conn.close()

    ignored = SimpleNamespace(agent_id=agent_id, name="ignored")
    main = SimpleNamespace(agent_id=None, name="main")

    class Reader:
        def find(self, harness, session_id, *, root=None):
            return SimpleNamespace(hits=(
                SimpleNamespace(compressed=compressed, source=ignored),
                SimpleNamespace(compressed=False, source=main),
            ))

        def last_request(self, source):
            if source is ignored:
                raise AssertionError("an ignored hit was read")
            return SimpleNamespace(request=None, ended="start")

        def records_back(self, source, *, kinds=None):
            return [SimpleNamespace(
                agent_id=None, role="assistant", synthetic=True, flags=FLAGS,
                time=1.0, text=ERROR)]

    assert brief_result.synthetic_only(
        "claude", "session-1", row, sessions=Reader()) == brief_result.Synthetic(
            ERROR, 1)


def test_a_slot_run_with_only_a_credit_error_is_requeued_once(
        sessions, usage, brief, tmp_path, monkeypatch):
    monkeypatch.setattr(tick, "marks_fired", lambda *args, **kwargs: tick.MarksFired())
    launcher, job, row = _start(usage, brief, tmp_path)
    add(brief, tmp_path, "--id", "after", "--harness", "claude", "--after", "j")
    _transcript(sessions, tmp_path, row.session_id)
    now = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)

    settled = _settle(job, row, usage, now, status=None, slot=True)

    assert (settled.state, settled.reason, settled.runs[0]["end"]["outcome"]) == (
        "waiting", "synthetic-error", "synthetic-error")
    assert settled.runs[0]["end"]["error"] == ERROR
    assert find("after").state == "waiting"
    handoff = tick.handoff_path(settled, settled.runs[0]).read_text()
    assert handoff.startswith("state: blocked: synthetic-error:")
    assert ERROR in handoff and "no reset stated" in handoff and "requeued once" in handoff
    shown = times.moment(store.stamp(now + timedelta(seconds=60)))
    assert f"the lane waits until {shown};" in handoff
    conn = store.connect()
    try:
        events = queue_store.events(conn, settled.seq)
    finally:
        conn.close()
    synthetic = [event for event in events if event.kind == "synthetic-error"]
    assert [(event.detail["words"], event.detail["replies"], event.detail["from"],
             event.detail["again"]) for event in synthetic] == [
                 (ERROR, 1, "backoff", False)]
    assert not [event for event in events if event.kind in ("brief-completed", "retry")]
    assert [event.detail["delay_s"] for event in events
            if event.kind == "lane-backoff"] == [60]
    notices = [event.detail["text"] for event in events if event.kind == "notice"]
    assert len(notices) == 1 and "not counted as done" in notices[0]
    assert f"not before {shown} (no reset stated)" in notices[0]
    assert launcher.requests[0].typed.get("handoff") is None


def test_the_lane_stays_held_until_its_backoff_ends(
        sessions, usage, brief, tmp_path, monkeypatch):
    monkeypatch.setattr(tick, "marks_fired", lambda *args, **kwargs: tick.MarksFired())
    launcher, job, row = _start(usage, brief, tmp_path)
    _transcript(sessions, tmp_path, row.session_id)
    now = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)
    _settle(job, row, usage, now, status=None, slot=True)

    run_tick(usage, launcher, at=now + timedelta(seconds=59))
    assert find("j").state == "waiting" and len(launcher.requests) == 1
    assert "backoff" in (find("j").reason or "")
    run_tick(usage, launcher, at=now + timedelta(seconds=60))
    assert len(launcher.requests) == 2


@pytest.mark.parametrize(("real_before", "real_after"), [
    (True, False),
    (False, True),
])
def test_a_real_turn_keeps_the_slot_end_done(
        sessions, usage, brief, tmp_path, monkeypatch, real_before, real_after):
    monkeypatch.setattr(tick, "marks_fired", lambda *args, **kwargs: tick.MarksFired())
    _, job, row = _start(usage, brief, tmp_path)
    _transcript(sessions, tmp_path, row.session_id,
                real_before=real_before, real_after=real_after)
    now = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)

    settled = _settle(job, row, usage, now, status=None, slot=True)

    assert settled.state == "done"
    assert "brief-completed" in [event.kind for event in _events(settled)]
    assert "synthetic-error" not in [event.kind for event in _events(settled)]


@pytest.mark.parametrize("guard", ["marks", "commits"])
def test_a_run_with_marks_or_commits_keeps_its_existing_outcome(
        sessions, usage, brief, tmp_path, monkeypatch, guard):
    _, job, row = _start(usage, brief, tmp_path)
    _transcript(sessions, tmp_path, row.session_id)
    if guard == "marks":
        monkeypatch.setattr(
            tick, "marks_fired", lambda *args, **kwargs: tick.MarksFired(notice=1.0))
    else:
        monkeypatch.setattr(tick, "marks_fired", lambda *args, **kwargs: tick.MarksFired())
        monkeypatch.setattr(tick, "run_commits", lambda *args, **kwargs: {"commits": ["abc123"]})
    now = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)

    settled = _settle(job, row, usage, now, status=None, slot=True)

    assert settled.state == "done"
    assert "synthetic-error" not in [event.kind for event in _events(settled)]


def test_a_run_handoff_keeps_its_existing_outcome(
        sessions, usage, brief, tmp_path, monkeypatch):
    monkeypatch.setattr(tick, "marks_fired", lambda *args, **kwargs: tick.MarksFired())
    _, job, row = _start(usage, brief, tmp_path)
    _transcript(sessions, tmp_path, row.session_id)
    handoff = tick.handoff_path(job, job.last_run)
    handoff.parent.mkdir(parents=True, exist_ok=True)
    handoff.write_text("state: done\n")
    now = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)

    settled = _settle(job, row, usage, now, status=None, slot=True)

    assert settled.state == "done"
    assert handoff.read_text() == "state: done\n"
    assert "synthetic-error" not in [event.kind for event in _events(settled)]


def test_a_stateless_run_handoff_is_never_overwritten(
        sessions, usage, brief, tmp_path, monkeypatch):
    monkeypatch.setattr(tick, "marks_fired", lambda *args, **kwargs: tick.MarksFired())
    _, job, row = _start(usage, brief, tmp_path)
    _transcript(sessions, tmp_path, row.session_id)
    handoff = tick.handoff_path(job, job.last_run)
    handoff.parent.mkdir(parents=True, exist_ok=True)
    handoff.write_text("work in progress\n")
    now = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)

    settled = _settle(job, row, usage, now, status=None, slot=True)

    assert settled.state == "waiting"
    assert handoff.read_text() == "work in progress\n"


def test_the_lane_backoff_is_capped_at_900_seconds(
        sessions, usage, brief, tmp_path, monkeypatch):
    monkeypatch.setattr(tick, "marks_fired", lambda *args, **kwargs: tick.MarksFired())
    _, job, row = _start(usage, brief, tmp_path)
    conn = store.connect()
    try:
        for number in range(4):
            queue_store.add_event(
                conn, job, "lane-backoff",
                {"entry": "a1", "request_id": f"prior-{number}",
                 "until": "2026-12-20T12:00:00Z"})
    finally:
        conn.close()
    _transcript(sessions, tmp_path, row.session_id)
    now = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)

    settled = _settle(job, row, usage, now, status=None, slot=True)

    [backoff] = [event for event in _events(settled)
                 if event.kind == "lane-backoff"
                 and event.detail.get("request_id") == job.request_id]
    assert backoff.detail["delay_s"] == 900


def test_a_second_synthetic_only_run_fails_and_holds_its_waiter(
        sessions, usage, brief, tmp_path, monkeypatch):
    monkeypatch.setattr(tick, "marks_fired", lambda *args, **kwargs: tick.MarksFired())
    launcher, job, row = _start(usage, brief, tmp_path)
    add(brief, tmp_path, "--id", "after", "--harness", "claude", "--after", "j")
    _transcript(sessions, tmp_path, row.session_id)
    now = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)
    _settle(job, row, usage, now)

    run_tick(usage, launcher, at=now + timedelta(seconds=60))
    second = find("j")
    assert second.state == "running" and len(second.runs) == 2
    assert "handoff" not in launcher.requests[-1].typed
    second_row = _row_home(second.request_id, tmp_path)
    _transcript(sessions, tmp_path, second_row.session_id)

    ended = _settle(second, second_row, usage, now + timedelta(seconds=61))
    assert (ended.state, ended.reason, ended.runs[-1]["end"]["outcome"]) == (
        "failed", "synthetic-error", "synthetic-error")
    comms = Comms()
    run_tick(usage, launcher, comms=comms, at=now + timedelta(seconds=62))
    assert find("after").reason == "after-failed j"
    conn = store.connect()
    try:
        events = queue_store.events(conn, ended.seq)
    finally:
        conn.close()
    errors = [event for event in events if event.kind == "synthetic-error"]
    assert [event.detail["again"] for event in errors] == [False, True]
    assert [event.detail["delay_s"] for event in events
            if event.kind == "lane-backoff"] == [60, 120]
    notices = [event.detail["text"] for event in events if event.kind == "notice"]
    assert any("--again j" in text for text in notices)


def test_a_different_outcome_between_synthetic_errors_resets_the_count(
        sessions, usage, brief, tmp_path, monkeypatch):
    monkeypatch.setattr(tick, "marks_fired", lambda *args, **kwargs: tick.MarksFired())
    launcher, job, row = _start(usage, brief, tmp_path)
    _transcript(sessions, tmp_path, row.session_id)
    now = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)
    _settle(job, row, usage, now)

    run_tick(usage, launcher, at=now + timedelta(seconds=60))
    second = find("j")
    second_row = _row_home(second.request_id, tmp_path)
    tick.handoff_path(second, second.last_run).write_text("state: left\n")
    middle = _settle(second, second_row, usage, now + timedelta(seconds=61))
    assert middle.runs[-1]["end"]["outcome"] == "left"

    run_tick(usage, launcher, at=now + timedelta(seconds=62))
    third = find("j")
    third_row = _row_home(third.request_id, tmp_path)
    _transcript(sessions, tmp_path, third_row.session_id)
    settled = _settle(third, third_row, usage, now + timedelta(seconds=63))

    assert (settled.state, settled.reason, settled.runs[-1]["end"]["outcome"]) == (
        "waiting", "synthetic-error", "synthetic-error")


@pytest.mark.parametrize("account_source", [
    "the command",
    "the preset's account",
    "the rotation entry's usage_account",
])
def test_a_pinned_account_reset_holds_the_lane_until_that_time(
        sessions, usage, brief, tmp_path, monkeypatch, account_source):
    monkeypatch.setattr(tick, "marks_fired", lambda *args, **kwargs: tick.MarksFired())
    now = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)
    reset = now + timedelta(hours=1)
    usage = ResetUsage(reset.timestamp())
    _, job, row = _start(usage, brief, tmp_path)
    job = _with_account(job, source=account_source)
    _transcript(sessions, tmp_path, row.session_id)
    usage.asked_accounts.clear()

    settled = _settle(job, row, usage, now)
    conn = store.connect()
    try:
        [event] = [event for event in queue_store.events(conn, settled.seq)
                   if event.kind == "synthetic-error"]
    finally:
        conn.close()
    assert (event.detail["from"], event.detail["until"]) == (
        "usage", store.stamp(reset))
    assert usage.asked_accounts == ["account-1"]
    handoff = tick.handoff_path(settled, settled.last_run).read_text()
    assert f"usage states room at {times.moment(store.stamp(reset))};" in handoff
    assert store.stamp(reset) not in handoff


def test_an_unpinned_account_never_asks_usage_for_a_synthetic_end(
        sessions, brief, tmp_path, monkeypatch):
    monkeypatch.setattr(tick, "marks_fired", lambda *args, **kwargs: tick.MarksFired())
    now = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)
    usage = ResetUsage((now + timedelta(days=3)).timestamp())
    _, job, row = _start(usage, brief, tmp_path)
    assert job.last_run["account_source"] not in {
        "the command", "the preset's account", "the rotation entry's usage_account"}
    _transcript(sessions, tmp_path, row.session_id)
    usage.asked_accounts.clear()

    settled = _settle(job, row, usage, now, status=None, slot=True)

    [event] = [event for event in _events(settled)
               if event.kind == "synthetic-error"]
    assert event.detail["from"] == "backoff"
    assert event.detail["until"] == store.stamp(now + timedelta(seconds=60))
    assert usage.asked_accounts == []


def test_a_pinned_account_with_an_api_key_helper_uses_the_backoff(
        sessions, brief, tmp_path, monkeypatch):
    monkeypatch.setattr(tick, "marks_fired", lambda *args, **kwargs: tick.MarksFired())
    now = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)
    usage = ResetUsage((now + timedelta(days=3)).timestamp())
    _, job, row = _start(usage, brief, tmp_path)
    job = _with_account(job, source="the preset's account")
    row = _with_settings(row, tmp_path, {"apiKeyHelper": "print-key"})
    _transcript(sessions, tmp_path, row.session_id)
    usage.asked_accounts.clear()

    settled = _settle(job, row, usage, now, status=None, slot=True)

    [event] = [event for event in _events(settled)
               if event.kind == "synthetic-error"]
    assert event.detail["from"] == "backoff"
    assert event.detail["until"] == store.stamp(now + timedelta(seconds=60))
    assert usage.asked_accounts == []


@pytest.mark.parametrize(("adapter_error", "expected"), [
    (ERROR, ("waiting", "synthetic-error")),
    ("429 Too Many Requests", ("waiting", "rate-limited")),
])
def test_a_headless_synthetic_failure_is_requeued_unless_it_is_rate_limited(
        sessions, usage, brief, tmp_path, monkeypatch, adapter_error, expected):
    monkeypatch.setattr(tick, "marks_fired", lambda *args, **kwargs: tick.MarksFired())
    launcher = Launcher(argv=("moxi", "comms", "claude", "--headless"))
    _, job, row = _start(usage, brief, tmp_path, launcher)
    write_brief_result(job.request_id, "error", adapter_error)
    _transcript(sessions, tmp_path, row.session_id)
    now = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)

    settled = _settle(job, row, usage, now)
    assert (settled.state, settled.reason) == expected
