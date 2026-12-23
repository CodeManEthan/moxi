"""The run queue's page data: `/api/queue` and `/api/queue-job` through loopback's strict
app, `tick.listing()`'s rotation entries and job ordering, and `room.pulls`."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

from moxi import proc
from moxi_dev.testing import PROC_WAIT_S

from moxi_launcher import (
    compose,
    counting,
    pagehandlers,
    presets,
    queue,
    queue_store,
    room,
    rotation,
    store,
    tick,
)
from test_counting import caps_of, mark, me, running_job, waiting_job
from test_page import declared_by_route, get, post


def _write_presets(text: str) -> Path:
    path = presets.path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _write_room(answers: dict) -> Path:
    path = tick.state_dir() / tick.ROOM_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(answers), encoding="utf-8")
    return path


def test_queue_read_creates_no_launch_log_and_returns_empty():
    assert not store.path().exists()
    status, said, _ = get("/api/queue")
    assert status == 200
    assert said["state"] == "up"
    assert said["entries"] == []
    assert said["jobs"] == []
    assert said["walked"] == 0
    assert said["presets_error"] is None
    assert not store.path().exists()


def test_queue_lists_rotation_entries_in_file_order_with_answers_refusals_and_wrap_notes(
        monkeypatch):
    _write_presets(
        """
[project.grok-q]
harness = "grok"

[rotation.grok]
preset = "project.grok-q"
max_running = 2
wall_clock_s = 10800
[rotation.grok.limit]
marks = [{ window = "7d", percent = 80 }]
wrap_marks = [{ window = "7d", percent = 85 }]

[rotation.codex]
in_rotation = false
max_running = 4
wall_clock_s = 14400
[rotation.codex.limit]
marks = [{ window = "5h", percent = 90 }]
wrap_marks = [{ window = "5h", percent = 92 }]

[rotation.anti]
harness = "antigravity"
max_running = 1
"""
    )
    _write_room({
        "grok": {
            "has_room": False, "wrap": False, "reason": "at-mark",
            "why": "7d at 82% (mark 80%)", "window": "7d", "used_percent": 82,
            "room_at": 1_796_000_000.0, "at": "2026-11-30T10:00:00Z",
        },
        # codex intentionally omitted so it reads unread
    })
    fake_usage = SimpleNamespace(check_rule=lambda h, r: [])
    monkeypatch.setattr(room, "usage_api", lambda: fake_usage)
    monkeypatch.setattr(compose, "installed", lambda: frozenset({"turns"}))
    monkeypatch.setattr(compose, "host_script", lambda: None)
    monkeypatch.setattr("moxi_launcher.first.turns_api", lambda quiet=False: object())

    status, said, _ = get("/api/queue")
    assert status == 200 and said["state"] == "up"
    entries = said["entries"]
    assert [entry["name"] for entry in entries] == ["grok", "codex", "anti"]

    grok, codex, anti = entries
    assert grok["harness"] == "grok"
    assert grok["in_rotation"] is True
    assert grok["running"] == 0 and grok["max_running"] == 2
    assert grok["wall_clock_s"] == 10800
    assert grok["pulled"] is False
    assert grok["answer"]["has_room"] is False
    assert grok["answer"]["why"] == "7d at 82% (mark 80%)"
    assert grok["answer"]["used_percent"] == 82.0
    assert grok["answer"]["room_expected"] == room.expected(1_796_000_000.0)
    assert grok["refused"] == []
    assert "without turns" in (grok["wrap_marks_note"] or "")

    assert codex["harness"] == "codex"
    assert codex["in_rotation"] is False
    assert codex["max_running"] == 4
    assert codex["pulled"] is True
    assert codex["answer"] is None
    assert "Codex host can't start here" in (codex["wrap_marks_note"] or "")

    assert anti["harness"] == "antigravity"
    assert anti["refused"] == []

    # CLI listing text matches the same data.
    listed = tick.listing()
    joined = "\n".join(listed.lines)
    assert "wall clock 10800 s" in joined
    assert "early clear shows after a run by hand" in joined
    assert "unread" in joined
    assert "wrap_marks can't reach its runs" in joined


def test_wrap_marks_note_is_none_when_turns_reaches_slot_and_warns_without_turns():
    item = rotation.entry("claude", {
        "harness": "claude", "target": "slot",
        "limit": {"wrap_marks": [{"window": "5h", "percent": 92}]},
    })
    assert tick.wrap_marks_note(item, links=frozenset({"turns"})) is None
    note = tick.wrap_marks_note(item, links=frozenset())
    assert note is not None and "turns is not installed" in note


def test_queue_without_usage_invents_no_numbers_and_surfaces_usage_missing_warning(monkeypatch):
    _write_presets(
        """
[rotation.claude]
max_running = 1
[rotation.claude.limit]
marks = [{ window = "5h", percent = 90 }]
"""
    )
    monkeypatch.setattr(room, "usage_api", lambda: None)
    status, said, _ = get("/api/queue")
    assert status == 200 and said["state"] == "up"
    [entry] = said["entries"]
    assert entry["answer"] is None
    assert entry["pulled"] is False
    assert any("usage is not installed" in warning for warning in entry["warnings"])


def test_queue_preserves_listing_pick_order_running_facts_command_summary_and_ended(tmp_path):
    conn = store.connect()
    try:
        req_id = "req-run-1"
        store.insert(conn, request_id=req_id, by="queue", harness="codex", target="headless",
                     cwd=str(tmp_path), argv=["codex"], env={}, posture="go",
                     values={"model": "gpt-5.6-sol"}, session_id="sess-1")
        running = queue_store.add(
            conn, job_id="run-1", by="ann", work="build", harness="codex", chain="c1",
            notify="lead", cwd=str(tmp_path), brief="Build feature.", settings={"cwd": str(tmp_path)},
        )
        queue_store.update(
            conn, running.seq, expect=("waiting",), state="running", entry="codex",
            request_id=req_id,
            runs=[{"n": 1, "request_id": req_id, "entry": "codex", "harness": "codex",
                   "started_at": "2026-12-01T10:00:00Z", "ends_by": "2026-12-01T14:00:00Z",
                   "bound_s": 14400, "bound_from": "entry"}],
        )
        w1 = queue_store.add(
            conn, job_id="wait-a", by="ann", work="build", harness="claude,codex", chain="c2",
            notify="lead", cwd=str(tmp_path), brief="First added.",
            settings={"harness": ["claude", "codex"], "cwd": str(tmp_path)},
        )
        w2 = queue_store.add(
            conn, job_id="wait-b", by="ann", work="build", harness="any", chain="c3",
            notify="lead", cwd=str(tmp_path), brief="Moved first.", settings={"cwd": str(tmp_path)},
        )
        cont = queue_store.add(
            conn, job_id="cont-1", by="ann", work="build", harness="codex", chain="c4",
            notify="lead", cwd=str(tmp_path), brief="Continuing.", settings={"cwd": str(tmp_path)},
        )
        queue_store.update(conn, cont.seq, expect=("waiting",), state="continuing",
                           reason="no-room codex: 5h at 92%")
        held = queue_store.add(
            conn, job_id="held-1", by="ann", work="build", harness="any", chain="c5",
            notify="lead", cwd=str(tmp_path), brief="Held job.",
            settings={"cwd": str(tmp_path), "held_from": "waiting"},
        )
        queue_store.update(conn, held.seq, expect=("waiting",), state="held", reason="paused")
        cmd = queue_store.add(
            conn, job_id="cmd-1", by="ann", work="command", harness="command", chain="cmd-1",
            notify="lead", cwd=str(tmp_path), brief="",
            settings={"command": True, "argv": [sys.executable, "check.py", "--fast", "left-out-word"],
                      "cwd": str(tmp_path)},
        )
        ended = queue_store.add(
            conn, job_id="done-1", by="ann", work="check", harness="claude", chain="c6",
            notify="lead", cwd=str(tmp_path), brief="Done job.", settings={"cwd": str(tmp_path)},
        )
        queue_store.update(conn, ended.seq, expect=("waiting",), state="done",
                           reason="done")
        # Move wait-b ahead of wait-a using queue first.
        queue_store.write_first_ranks(conn, [w2.job_id], clear=False)
    finally:
        conn.close()

    status, said, _ = get("/api/queue")
    assert status == 200 and said["state"] == "up"
    assert said["walked"] == 4
    by_group = {}
    for row in said["jobs"]:
        by_group.setdefault(row["group"], []).append(row)

    [r] = by_group["running"]
    assert r["job_id"] == "run-1"
    assert r["model"] == "gpt-5.6-sol"
    assert r["session_id"] == "sess-1"
    assert r["request_id"] == req_id
    assert r["since"] == "2026-12-01T10:00:00Z"
    assert r["ends_by"] == "2026-12-01T14:00:00Z"
    assert r["bound_s"] == 14400 and r["bound_from"] == "entry"

    # Waiting order must match tick.listing() exactly: cont-1 (pos 1), wait-b (first, pos 2),
    # wait-a (pos 3), held-1 (no position), cmd-1 (pos 4).
    waiting_ids = [row["job_id"] for row in by_group["waiting"]]
    assert waiting_ids == ["cont-1", "wait-b", "wait-a", "held-1", "cmd-1"]
    waiting_map = {row["job_id"]: row for row in by_group["waiting"]}
    assert waiting_map["cont-1"]["position"] == 1
    assert waiting_map["wait-b"]["position"] == 2
    assert waiting_map["wait-b"]["moved_first"] is True
    assert waiting_map["wait-a"]["position"] == 3
    assert waiting_map["wait-a"]["harnesses"] == ["claude", "codex"]
    assert waiting_map["held-1"]["position"] is None
    assert waiting_map["cmd-1"]["position"] == 4
    assert waiting_map["cmd-1"]["harness"] == "command"
    assert "check.py" in (waiting_map["cmd-1"]["summary"] or "")
    assert "left-out-word" not in (waiting_map["cmd-1"]["summary"] or "")

    assert [row["job_id"] for row in by_group["ended"]] == ["done-1"]
    assert by_group["ended"][0]["state"] == "done"

    # Sanity check unused locals are the rows we created.
    assert w1.seq and cmd.seq


def test_queue_job_detail_returns_settings_brief_runs_handoffs_and_events(tmp_path):
    conn = store.connect()
    try:
        req_id = "req-detail-1"
        store.insert(conn, request_id=req_id, by="queue", harness="claude", target="headless",
                     cwd=str(tmp_path), argv=["claude"], env={}, posture="go",
                     values={"model": "opus"}, session_id="sess-detail")
        created = queue_store.add(
            conn, job_id="detail-job", by="ann", work="build", harness="claude",
            chain="chain-d", notify="lead", cwd=str(tmp_path),
            brief="Fix the bug.\nSecond line of brief.",
            settings={"harness": ["claude"], "cwd": str(tmp_path), "wall_clock_s": 3600,
                      "effort": "high"},
        )
        queue_store.update(
            conn, created.seq, expect=("waiting",), state="done", entry="claude",
            request_id=req_id,
            runs=[{"n": 1, "request_id": req_id, "entry": "claude", "harness": "claude",
                   "bound_s": 3600, "bound_from": "job", "ends_by": "2026-12-01T11:00:00Z",
                   "end": {"outcome": "done", "status": 0}}],
            events=[queue_store.NewEvent("launched", {"entry": "claude", "request_id": req_id})],
        )
        handoff_file = tick.handoff_path(created, {"n": 1})
        handoff_file.parent.mkdir(parents=True, exist_ok=True)
        handoff_file.write_text("state: done\nAll tests pass.\n", encoding="utf-8")
    finally:
        conn.close()

    status, said, _ = get("/api/queue-job", f"job_id=detail-job&seq={created.seq}")
    assert status == 200 and said["state"] == "up" and said["refused"] is None
    item = said["item"]
    assert item["job_id"] == "detail-job"
    assert item["brief"] == "Fix the bug.\nSecond line of brief."
    assert item["wall_clock_note"] == "3600 s, the job's own"
    assert {"name": "effort", "value": "high"} in item["settings"]
    assert len(item["runs"]) == 1
    run = item["runs"][0]
    assert run["request_id"] == req_id
    assert run["session_id"] == "sess-detail"
    assert run["model"] == "opus"
    assert run["handoff_path"] == str(handoff_file)
    assert run["handoff_first_line"] == "state: done"
    assert run["handoff_note"] is None
    assert "3600 s from its job" in run["bound_words"]
    assert any(event["kind"] == "launched" for event in item["events"])

    # Missing job returns a refusal, not an error.
    status, missing, _ = get("/api/queue-job", "job_id=no-such-job")
    assert status == 200 and missing["state"] == "up"
    assert missing["item"] is None
    assert missing["refused"]["code"] == "no-job"


def test_presets_error_is_reported_in_queue_without_crashing():
    _write_presets("not valid toml === [\n")
    status, said, _ = get("/api/queue")
    assert status == 200 and said["state"] == "up"
    assert said["entries"] == []
    assert said["presets_error"] is not None


def test_version_reads_queue_room_and_presets_stamps():
    version = pagehandlers._Version()
    try:
        before = version.read()
        _write_room({"codex": {"has_room": True, "wrap": False, "reason": "under", "why": "ok"}})
        after = version.read()
        assert after != before
    finally:
        version.close()


def test_queue_acts_hold_release_remove_and_refuse_running_or_ended(tmp_path):
    conn = store.connect()
    try:
        waiting = queue_store.add(
            conn, job_id="act-wait", by="ann", work="build", harness="any", chain="act-wait",
            notify="lead", cwd=str(tmp_path), brief="Wait.", settings={"cwd": str(tmp_path)},
        )
        running = queue_store.add(
            conn, job_id="act-run", by="ann", work="build", harness="codex", chain="act-run",
            notify="lead", cwd=str(tmp_path), brief="Run.", settings={"cwd": str(tmp_path)},
        )
        queue_store.update(conn, running.seq, expect=("waiting",), state="running", entry="codex")
    finally:
        conn.close()

    # Hold waiting job.
    status, said = post("/api/queue-hold", {"job_id": "act-wait", "reason": "wait a minute"})
    assert status == 200 and said["refused"] is None
    assert any("held act-wait" in line for line in said["lines"])

    # Holding again refuses cleanly.
    status, refused = post("/api/queue-hold", {"job_id": "act-wait"})
    assert status == 200 and refused["refused"]["code"] == "not-waiting"

    # Release back to waiting.
    status, said = post("/api/queue-release", {"job_id": "act-wait"})
    assert status == 200 and said["refused"] is None
    assert any("released act-wait" in line for line in said["lines"])

    # Releasing a non-held job refuses cleanly.
    status, refused = post("/api/queue-release", {"job_id": "act-wait"})
    assert status == 200 and refused["refused"]["code"] == "not-held"

    # Remove refuses a running job (the page removes waiting jobs only).
    status, refused = post("/api/queue-remove", {"job_id": "act-run"})
    assert status == 200 and refused["refused"]["code"] == "running"

    # Remove succeeds on a waiting job and refuses once ended.
    status, said = post("/api/queue-remove", {"job_id": "act-wait"})
    assert status == 200 and said["refused"] is None
    assert any("removed act-wait" in line for line in said["lines"])

    status, refused = post("/api/queue-remove", {"job_id": "act-wait"})
    assert status == 200 and refused["refused"]["code"] == "ended"
    assert waiting.seq


def test_queue_tick_act_runs_tick_and_asks_usage_afresh(monkeypatch, tmp_path):
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": False})
    monkeypatch.setattr(tick, "teller_api", lambda: None)
    status, said = post("/api/queue-tick", {})
    assert status == 200 and said["refused"] is None
    assert said["outcome"] == "ticked" and said["enabled"] is False
    assert any("queue.enabled" in line for line in said["lines"])

    # With switch on, a waiting job and a rotation entry, Tick now asks usage afresh and
    # writes the new answer into queue-room.json.
    _write_presets(
        """
[rotation.codex]
max_running = 1
[rotation.codex.limit]
marks = [{ window = "5h", percent = 90 }]
"""
    )
    conn = store.connect()
    try:
        queue_store.add(
            conn, job_id="tick-wait", by="ann", work="build", harness="codex", chain="tick-wait",
            notify="lead", cwd=str(tmp_path), brief="Tick me.",
            settings={"harness": ["codex"], "cwd": str(tmp_path)},
        )
    finally:
        conn.close()
    asks: list[str] = []
    fake_usage = SimpleNamespace(
        check_rule=lambda h, r: [],
        room=lambda h, r, usage_account=None: (
            asks.append(h),
            SimpleNamespace(has_room=False, wrap=False, reason="at-mark",
                            why="5h at 95% (mark 90%)", window="5h", used_percent=95.0,
                            room_at=1_796_000_000.0),
        )[1],
    )
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True})
    monkeypatch.setattr(tick.usage_client, "api", lambda: fake_usage)
    monkeypatch.setattr(room, "usage_api", lambda: fake_usage)

    status, said = post("/api/queue-tick", {})
    assert status == 200 and said["refused"] is None
    assert said["outcome"] == "ticked" and said["enabled"] is True
    assert asks == ["codex"]

    status, listed, _ = get("/api/queue")
    assert status == 200
    [entry] = listed["entries"]
    assert entry["answer"]["why"] == "5h at 95% (mark 90%)"


# -- the command count ----------------------------------------------------------------------


def _running_agent(conn, cwd: Path) -> queue_store.Job:
    request_id = "req-agent-count"
    store.insert(conn, request_id=request_id, by="queue", harness="codex", target="headless",
                 cwd=str(cwd), argv=["codex"], env={}, posture="go", values={})
    job = queue_store.add(conn, job_id="agent", by="ann", work="build", harness="codex",
                          chain="agent", notify=None, cwd=str(cwd), brief="Build.",
                          settings={"cwd": str(cwd)})
    found = queue_store.update(
        conn, job.seq, expect=("waiting",), state="running", entry="codex",
        request_id=request_id,
        runs=[{"n": 1, "request_id": request_id, "entry": "codex", "harness": "codex"}])
    assert found is not None
    return found


def _queue_rows() -> tuple[dict, dict[str, dict]]:
    status, said, _ = get("/api/queue")
    assert status == 200 and said["state"] == "up", said
    return said, {row["job_id"]: row for row in said["jobs"]}


def _counts(**changes: int) -> dict[str, int]:
    found = {"in_count": 0, "commands_max": 0, "counted_waiting": 0, "out": 0,
             "run_waits_max": 0, "wanting_in": 0, "watchers": 0, "watchers_max": 0}
    found.update(changes)
    return found


def test_queue_gives_each_running_jobs_count_words_as_queue_list_prints_them(
        monkeypatch, tmp_path):
    monkeypatch.setattr(tick, "_settings",
                        lambda: caps_of(commands=8, run_waits=4, watchers=2))
    conn = store.connect()
    try:
        running_job(conn, "plain")
        said_jobs = [
            running_job(conn, "out", count_wait=mark(me())),
            running_job(conn, "counted", count_wait=mark(me(), counted=True)),
            running_job(conn, "wants", count_wait=mark(me(), wants_in_since=store.now())),
            running_job(conn, "apart", watcher=True, apart=True),
        ]
        _running_agent(conn, tmp_path)
        waiting_job(conn, "later-watch", watcher=True)
        words = {job.job_id: counting.words(queue_store.get(conn, job.seq))
                 for job in said_jobs}
    finally:
        conn.close()

    said, rows = _queue_rows()
    listed = tick.listing()
    assert said["counts"] == listed.data["counts"] == _counts(
        in_count=2, commands_max=8, counted_waiting=1, out=2, run_waits_max=4, wanting_in=1,
        watchers=1, watchers_max=2)
    assert words["out"].startswith("outside the command count: waits for the check lock")
    assert words["counted"].startswith("in the command count: waits for the check lock")
    assert words["wants"].startswith("outside the command count: holds its place")
    assert words["apart"] == "a watcher, counted apart (queue.watchers_max)"
    for job_id, said_words in words.items():
        assert rows[job_id]["count"] == said_words, job_id
        [line] = [line for line in listed.lines if line.startswith(f"  {job_id}  ")]
        assert line.endswith(f"; {said_words}"), line
    assert [rows[job_id]["watcher"] for job_id in words] == [False, False, False, True]
    for job_id in ("plain", "agent"):
        assert (rows[job_id]["count"], rows[job_id]["watcher"]) == (None, False), job_id
    assert rows["later-watch"]["group"] == "waiting"
    assert (rows["later-watch"]["count"], rows["later-watch"]["watcher"]) == (None, True)


def test_queue_with_both_new_caps_at_0_and_no_mark_gives_no_count_words(
        monkeypatch, tmp_path):
    monkeypatch.setattr(tick, "_settings", lambda: caps_of(commands=4))
    conn = store.connect()
    try:
        running_job(conn, "first")
        running_job(conn, "second")
        _running_agent(conn, tmp_path)
        waiting_job(conn, "next")
    finally:
        conn.close()
    said, rows = _queue_rows()
    assert said["counts"] == _counts(in_count=2, commands_max=4)
    assert {job_id: row["count"] for job_id, row in rows.items()} == {
        "first": None, "second": None, "agent": None, "next": None}
    assert not any(row["watcher"] for row in rows.values())


def test_queue_counts_with_no_launch_log_are_zeros_with_the_caps_and_create_none(monkeypatch):
    monkeypatch.setattr(tick, "_settings",
                        lambda: caps_of(commands=3, run_waits=2, watchers=1))
    assert not store.path().exists()
    said, rows = _queue_rows()
    assert rows == {}
    assert said["counts"] == _counts(commands_max=3, run_waits_max=2, watchers_max=1)
    assert not store.path().exists()


def test_a_failed_queue_read_gives_no_counts(monkeypatch):
    def broken(**_: object) -> None:
        raise RuntimeError("the queue can't be read")

    monkeypatch.setattr(tick, "listing", broken)
    status, said, _ = get("/api/queue")
    assert status == 200 and said["state"] == "error"
    assert said["counts"] is None and said["jobs"] == []


def test_a_mark_naming_a_gone_process_reads_as_in_the_count(monkeypatch):
    monkeypatch.setattr(tick, "_settings", lambda: caps_of(commands=4, run_waits=2))
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone_id = proc.identity(gone.pid)
    gone.wait(timeout=PROC_WAIT_S)
    conn = store.connect()
    try:
        running_job(conn, "check", count_wait=mark(
            (gone.pid, gone_id.started if gone_id else 1.0)))
    finally:
        conn.close()
    said, rows = _queue_rows()
    assert said["counts"] == _counts(in_count=1, commands_max=4, run_waits_max=2)
    assert (rows["check"]["count"], rows["check"]["watcher"]) == (None, False)


def test_a_jobs_count_words_are_marked_redact_and_the_numbers_carry_no_mark():
    found = declared_by_route()
    for where in ("/api/queue", "/api/events topic queue"):
        assert found[where]["count"] == {"redact"}, where
        assert found[where]["watcher"] == {None}, where
        for key in _counts():
            assert found[where][key] == {None}, (where, key)
