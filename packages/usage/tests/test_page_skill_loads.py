"""`GET /api/skill-loads` through loopback's strict app, as `test_page` drives it: the
`skills` report from the index as it is, with `running`, its folders spelled for the
join and a zone it can't read refused."""

from __future__ import annotations

import asyncio
import time

import moxi.store
from moxi_sessions import api as sessions
from moxi_usage import store

from test_page import ask, fresh_handlers, get, served, turns  # noqa: F401

SESSION = "0190b000-0000-7000-8000-0000000000aa"


def seed(*, at):
    conn = store.open_index()
    try:
        touched: set[int] = set()
        with moxi.store.transaction(conn):
            file_id = store.upsert_file(
                conn, lane="claude", path="/p/a.jsonl", touched=touched, harness="claude",
                rank=0, kind="main", session_id=SESSION, read_at=at, first_ts=at, size=1,
                marks_read=1, prompts_read=1, loads_read=sessions.SKILL_LOAD_VERSION)
            store.upsert_loads(conn, file_id, [store.LoadRow(
                key=store.load_key("claude", "toolu_1", lane="claude", path="/p/a.jsonl"),
                load_id="toolu_1", harness="claude", name="review",
                skill_dir="C:\\Work\\Skills\\Review\\", via="skill", why=None, copy=0,
                final=1, turn="t1", agent=None, at=at, ok=1)], touched=touched)
            store.claim(conn, touched)
            store.set_meta(conn, store.META_LAST_PASS, str(at))
    finally:
        conn.close()


def test_the_route_answers_the_report_with_running():
    seed(at=time.time() - 60)
    body = get("/api/skill-loads", tz="UTC")
    assert body["tz"] == "UTC" and len(body["days"]) == 30 and body["running"] is False
    [row] = body["rows"]
    assert (row["name"], row["dir"], row["via"], row["loads"], row["in"]) == (
        "review", "c:/work/skills/review", "skill", 1, [0])
    assert row["counts"][-1] == 1
    assert body["sessions"] == [{"harness": "claude", "session": SESSION}]
    assert body["complete"] and body["missing"] == [] and body["last_pass"] is not None


def test_the_route_names_the_harnesses_whose_loads_it_counts_not_every_lane():
    seed(at=time.time() - 60)
    conn = store.open_index()
    try:
        with moxi.store.transaction(conn):
            store.upsert_file(
                conn, lane="pi", path="/p/pi.jsonl", touched=set(), harness="pi", rank=6,
                kind="main", session_id="pi-session", read_at=time.time(), size=1,
                marks_read=1, prompts_read=1, loads_read=sessions.SKILL_LOAD_VERSION)
    finally:
        conn.close()
    assert "pi" in {lane["harness"] for lane in get("/api/status")["lanes"]}
    body = get("/api/skill-loads")
    assert body["complete"] and body["harnesses"] == ["claude", "codex", "opencode"]


def test_the_route_with_no_index_names_it():
    body = get("/api/skill-loads")
    assert body["rows"] == [] and not body["complete"] and body["last_pass"] is None
    [item] = body["missing"]
    assert item["code"] == "index" and "moxi usage index" in item["note"]


def test_a_zone_the_route_cannot_read_is_a_400():
    status, body = asyncio.run(ask(served(), "/api/skill-loads", {"tz": "Mars/Olympus"}))
    assert status == 400 and "tz" in body["error"] and "Mars" not in body["error"]
