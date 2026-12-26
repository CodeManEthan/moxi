"""The launches running now on the launcher's page server, in process through loopback's
strict app: `gather_running`, `GET /api/running` and the stream's topic `running`."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import pytest
from moxi import proc
from moxi_dev.testing import PROC_WAIT_S
from test_page import _send, get, loopback, served
from test_page_state import Stream, quick

from moxi_launcher import api, first, names, page, pagehandlers, slots, store

SID = "5f6e7d8c-9b0a-4c1d-8e2f-3a4b5c6d7e8f"
CWD = "/srv/work/proj-a"
#: How the page server finds a harness's program, before the tests' fixture stands it in.
REAL_FOUND = pagehandlers._found
#: The keys of every entry, in the order they are declared.
ENTRY = ["request_id", "harness", "harness_name", "session_id", "name", "has_recorded_name",
         "identity", "seat", "where", "started_at",
         "model", "effort", "cache", "waits", "covered", "activity",
         "next_keep_alive_at", "round_step", "warn_at", "title"]


@pytest.fixture(autouse=True)
def fresh_handlers(monkeypatch):
    """Each test logs each failure class anew and starts its own feed; no other module
    reads as installed, and turns is not asked."""
    monkeypatch.setattr(pagehandlers, "_logged", set())
    monkeypatch.setattr(pagehandlers, "_current", None)
    monkeypatch.setattr(slots, "links", lambda name: False)
    monkeypatch.setattr(slots, "api", lambda: None)
    monkeypatch.setattr(first, "turns_api", lambda quiet=False: None)
    monkeypatch.setattr(pagehandlers, "_installed", None)
    monkeypatch.setattr(pagehandlers, "_found", lambda harness: False)


@pytest.fixture
def conn():
    conn = store.connect()
    yield conn
    conn.close()


def launched(conn, request_id: str, *, live: bool = True, target: str = "slot",
             cwd: str = CWD, at: str | None = None, values: dict | None = None,
             **more) -> None:
    """A Claude launch's row with a session id of its own, its process this test's own
    when `live`; its values `{"model": "opus"}` unless `values` are given."""
    me = proc.identity(os.getpid())
    store.insert(conn, request_id=request_id, by="alice", harness="claude", target=target,
                 cwd=cwd, values={"model": "opus"} if values is None else values,
                 argv=["claude"], env={},
                 posture="operator",
                 session_id=more.pop("session_id", f"session-{request_id}"),
                 slot="3" if target == "slot" else None, at=at or store.now(), **more)
    store.set_state(conn, request_id, "started", pid=me.pid,
                    pid_started=me.started if live else 1.0)


# --- the gather ------------------------------------------------------------------------------

def test_with_no_launch_log_nothing_runs():
    assert pagehandlers.gather_running() == {"state": "up", "detail": None, "count": 0,
                                             "sessions": [], "installed_harnesses": []}


def test_a_live_launch_is_sent_with_its_dir_and_nothing_joined(conn):
    launched(conn, "r1", identity="planner", project_key="proj-a", session_id=SID,
             at="2026-03-01T10:00:00.000000Z")
    value = pagehandlers.gather_running()
    assert value["state"] == "up" and value["count"] == 1
    [entry] = value["sessions"]
    assert list(entry) == ENTRY
    assert entry["request_id"] == "r1" and entry["harness"] == "claude"
    assert entry["harness_name"] == "Claude Code"
    assert entry["session_id"] == SID and entry["identity"] == "planner"
    assert entry["name"] == api.running()[0].name
    assert entry["where"] == {"target": "slot", "slot": "3", "project_key": "proj-a",
                              "folder": "proj-a"}
    assert entry["started_at"] == "2026-03-01T10:00:00.000000Z"
    assert (entry["model"], entry["effort"]) == ("opus", None)
    assert (entry["cache"], entry["waits"], entry["covered"], entry["activity"]) == (
        None, None, False, None)
    assert entry["next_keep_alive_at"] is None
    assert entry["seat"] is None
    assert (entry["round_step"], entry["warn_at"]) == (None, None)


def test_the_harness_name_is_the_one_a_person_set_asked_once_per_harness(conn, monkeypatch):
    from moxi import harnesses

    asked = []

    def shown(name, env=None):
        asked.append(name)
        return {"claude": "My Claude"}.get(name, name)

    monkeypatch.setattr(harnesses, "display_name", shown)
    launched(conn, "r1", at="2026-03-01T10:00:00.000000Z")
    launched(conn, "r2", at="2026-03-01T09:00:00.000000Z")
    sessions = pagehandlers.gather_running()["sessions"]
    assert [entry["harness_name"] for entry in sessions] == ["My Claude", "My Claude"]
    assert asked == ["claude"]


def test_the_seat_is_the_seat_preset_the_launch_was_made_from_and_null_for_any_other(conn):
    launched(conn, "seated", identity="planner", preset_kind="seat", preset_name="planner",
             at="2026-03-01T10:00:00.000000Z")
    launched(conn, "renamed", identity="reviewer", preset_kind="seat", preset_name="planner",
             at="2026-03-01T09:30:00.000000Z")
    launched(conn, "project", identity="atlas-lead", preset_kind="project",
             preset_name="atlas", at="2026-03-01T09:00:00.000000Z")
    launched(conn, "plain", identity="planner", at="2026-03-01T08:00:00.000000Z")
    by_id = {entry["request_id"]: entry for entry in pagehandlers.gather_running()["sessions"]}
    assert by_id["seated"]["seat"] == "planner"
    # The seat is the preset's name, whatever comms name the launch took.
    assert (by_id["renamed"]["seat"], by_id["renamed"]["identity"]) == ("planner", "reviewer")
    assert by_id["project"]["seat"] is None
    # A launch that typed the seat's name holds it by its identity, not by a seat.
    assert (by_id["plain"]["seat"], by_id["plain"]["identity"]) == (None, "planner")
    assert {launch.request_id: launch.seat for launch in api.running()} == {
        "seated": "planner", "renamed": "planner", "project": None, "plain": None}


def test_the_model_and_effort_are_the_launchs_own_and_null_where_it_set_none(conn):
    launched(conn, "both", values={"model": "sonnet", "effort": "high"},
             at="2026-03-01T10:00:00.000000Z")
    launched(conn, "unset", values={}, at="2026-03-01T09:00:00.000000Z")
    launched(conn, "empty", values={"model": "", "effort": ""},
             at="2026-03-01T08:00:00.000000Z")
    by_id = {entry["request_id"]: entry for entry in pagehandlers.gather_running()["sessions"]}
    assert (by_id["both"]["model"], by_id["both"]["effort"]) == ("sonnet", "high")
    assert (by_id["unset"]["model"], by_id["unset"]["effort"]) == (None, None)
    assert (by_id["empty"]["model"], by_id["empty"]["effort"]) == (None, None)


def test_kept_facts_never_cover_the_model_or_effort(conn):
    launched(conn, "r1", values={"model": "sonnet", "effort": "low"})
    [entry] = pagehandlers.gather_running(
        {"r1": {"model": "joined", "effort": "joined"}})["sessions"]
    assert (entry["model"], entry["effort"]) == ("sonnet", "low")


def test_the_dir_is_the_dirs_last_segment_and_no_path_is_sent(conn):
    launched(conn, "r1", target="headless", cwd="/srv/work/proj-b/sub/")
    [entry] = pagehandlers.gather_running()["sessions"]
    assert entry["where"] == {"target": "headless", "slot": None, "project_key": None,
                              "folder": "sub"}
    assert "cwd" not in entry
    assert "/srv" not in repr(entry)


def test_only_live_launches_are_sent_and_counted_newest_first(conn):
    launched(conn, "old", at="2026-03-01T09:00:00.000000Z")
    launched(conn, "ended", live=False, at="2026-03-01T10:00:00.000000Z")
    launched(conn, "new", at="2026-03-01T11:00:00.000000Z")
    value = pagehandlers.gather_running()
    assert value["count"] == 2
    assert [entry["request_id"] for entry in value["sessions"]] == ["new", "old"]


def test_kept_facts_are_laid_over_their_launch_by_request_id(conn):
    launched(conn, "r1", at="2026-03-01T09:00:00.000000Z")
    launched(conn, "r2", at="2026-03-01T10:00:00.000000Z")
    facts = {"cache": {"state": "warm", "until": "2026-03-01T10:30:00Z", "estimated": False},
             "waits": {"kind": "subagents", "count": 2}, "covered": True,
             "activity": {"at": "2026-03-01T10:05:00Z", "by": "you", "text": "Go on."},
             "next_keep_alive_at": "2026-03-01T10:15:00Z"}
    value = pagehandlers.gather_running({"r1": {**facts, "where": "not a joined fact"},
                                         "gone": facts})
    by_id = {entry["request_id"]: entry for entry in value["sessions"]}
    assert {key: by_id["r1"][key] for key in facts} == facts
    assert by_id["r1"]["where"]["folder"] == "proj-a"
    assert by_id["r2"]["covered"] is False and by_id["r2"]["cache"] is None
    assert by_id["r2"]["next_keep_alive_at"] is None
    assert value["count"] == 2


def test_a_read_that_fails_is_an_error_with_nothing_counted(monkeypatch):
    def broken(**_):
        raise PermissionError(13, "Permission denied: '/home/someone'")

    monkeypatch.setattr(api, "running", broken)
    assert pagehandlers.gather_running() == {
        "state": "error", "detail": pagehandlers.UNEXPECTED.format("PermissionError"),
        "count": 0, "sessions": [], "installed_harnesses": []}


# --- the route and its shape -----------------------------------------------------------------

def test_the_route_answers_the_running_launches_with_no_path(conn):
    launched(conn, "r1", identity="planner")
    launched(conn, "ended", live=False)
    status, data, raw = get("/api/running")
    assert status == 200
    assert data["state"] == "up" and data["count"] == 1
    assert [entry["request_id"] for entry in data["sessions"]] == ["r1"]
    assert list(data["sessions"][0]) == ENTRY
    assert CWD.encode() not in raw and b"/srv" not in raw


@pytest.mark.parametrize(("format_text", "expected"), [("%H:%M", "proj-a 09:00"),
                                                       ("%I:%M %p", "proj-a 09:00 AM")])
def test_the_route_distinguishes_a_rendered_clock_name_from_a_root_fallback(
        conn, format_text, expected):
    now = datetime(2026, 3, 1, 9, tzinfo=UTC)
    name = names.render(f"<project> <time:{format_text}>", names.Pieces(project="proj-a"),
                        now=now)
    launched(conn, "named", values={"name": name}, at=now.isoformat())
    root = Path.cwd().anchor
    launched(conn, "unnamed", cwd=root, values={}, at=now.isoformat())

    status, data, _ = get("/api/running")
    assert status == 200
    by_id = {entry["request_id"]: entry for entry in data["sessions"]}
    assert by_id["named"]["name"] == expected
    assert by_id["named"]["has_recorded_name"] is True
    assert by_id["unnamed"]["where"]["folder"] == ""
    assert by_id["unnamed"]["name"].startswith(f"{root} ")
    assert by_id["unnamed"]["has_recorded_name"] is False


def test_the_route_is_the_gateways_and_marks_the_activity_text():
    exported = loopback().export(page.PAGE)
    routes = {route["path"]: route for route in exported["routes"]}
    assert [path for path, route in routes.items() if route["gateway"]] == ["/api/running"]
    assert routes["/api/running"]["kind"] == "read"
    entry = page.RUNNING["sessions"].items.items
    assert entry["activity"].items["text"].mark == "redact"
    assert entry["has_recorded_name"].type == "bool" and entry["has_recorded_name"].mark is None
    assert "cwd" not in entry and set(entry["where"].items) == {
        "target", "slot", "project_key", "folder"}
    assert all(out.mark is None for out in entry["where"].items.values())


def test_the_model_and_effort_go_to_the_gateway_as_plain_nullable_names():
    entry = page.RUNNING["sessions"].items.items
    for key in ("model", "effort"):
        assert entry[key].type == "string" and entry[key].nullable and entry[key].mark is None
    [route] = [r for r in loopback().export(page.PAGE)["routes"]
               if r["path"] == "/api/running"]
    exported = route["returns"]["sessions"]["items"]["items"]
    for key in ("model", "effort"):
        assert exported[key] == {"type": "string", "mark": None, "nullable": True,
                                 "items": None}


def test_the_seat_goes_to_the_gateway_as_a_plain_nullable_name():
    entry = page.RUNNING["sessions"].items.items
    assert entry["seat"].type == "string" and entry["seat"].nullable
    assert entry["seat"].mark is None
    [route] = [r for r in loopback().export(page.PAGE)["routes"]
               if r["path"] == "/api/running"]
    exported = route["returns"]["sessions"]["items"]["items"]
    assert exported["seat"] == {"type": "string", "mark": None, "nullable": True,
                                "items": None}


def test_next_keep_alive_at_is_a_plain_nullable_time_the_gateway_sends_as_it_is():
    entry = page.RUNNING["sessions"].items.items
    due = entry["next_keep_alive_at"]
    assert due.type == "string" and due.nullable and due.mark is None
    [route] = [r for r in loopback().export(page.PAGE)["routes"]
               if r["path"] == "/api/running"]
    exported = route["returns"]["sessions"]["items"]["items"]
    assert route["gateway"] is True
    assert exported["next_keep_alive_at"] == {"type": "string", "mark": None,
                                              "nullable": True, "items": None}


def joined_due(monkeypatch, due: str | None) -> None:
    """The feed's joiner keeps `due` as the next keep-alive of every running launch."""
    def joined(self):
        return {each.request_id: {"session_id": each.session_id, "covered": due is not None,
                                  "next_keep_alive_at": due}
                for each in api.running()}

    monkeypatch.setattr(pagehandlers.joiner.Joiner, "joined", joined)


def test_the_route_and_the_topic_carry_the_next_keep_alive_through_loopback(conn,
                                                                           monkeypatch):
    quick(monkeypatch)
    monkeypatch.setattr(pagehandlers, "FIRST_JOIN_WAIT_S", 0.0)
    launched(conn, "r1")
    joined_due(monkeypatch, "2026-03-01T10:15:00Z")

    async def go():
        status, raw = await _send(served(), "GET", "/api/running", b"", None)
        feed = pagehandlers._current
        feed.task.cancel()
        feed.join_task.cancel()
        return status, raw

    status, raw = asyncio.run(go())
    [entry] = json.loads(raw)["sessions"]
    assert status == 200 and entry["next_keep_alive_at"] == "2026-03-01T10:15:00Z"
    assert entry["covered"] is True

    async def streamed():
        stream = Stream(served(), b"topics=running")
        try:
            name, data = await stream.next(PROC_WAIT_S)
            return name, data
        finally:
            await stream.close()

    name, data = asyncio.run(streamed())
    assert name == "running"
    assert data["sessions"][0]["next_keep_alive_at"] == "2026-03-01T10:15:00Z"


def test_a_call_of_the_route_starts_the_feed(conn, monkeypatch):
    quick(monkeypatch)
    launched(conn, "r1")
    real = pagehandlers.gather_running
    calls = []

    def counted(joined=None, live_rows=None):
        calls.append(joined)
        return real(joined, live_rows)

    monkeypatch.setattr(pagehandlers, "gather_running", counted)

    async def go():
        status, _ = await _send(served(), "GET", "/api/running", b"", None)
        assert status == 200 and len(calls) >= 1
        feed = pagehandlers._current
        assert feed is not None and feed.loop is asyncio.get_running_loop()
        assert not feed.task.done() and not feed.join_task.done()
        # The poller it started gathers the topic too, with no stream opened, and lays
        # the joiner's kept facts over it.
        async with asyncio.timeout(3):
            while len(calls) < 2:
                await asyncio.sleep(0.05)
        assert all(isinstance(joined, dict) for joined in calls)
        feed.task.cancel()
        feed.join_task.cancel()

    asyncio.run(go())


def test_the_stream_sends_the_running_topic_and_each_change(conn, monkeypatch):
    quick(monkeypatch)
    launched(conn, "r1", at="2026-03-01T09:00:00.000000Z")

    async def go():
        stream = Stream(served(), b"topics=running")
        try:
            name, data = await stream.next(PROC_WAIT_S)
            assert name == "running"
            assert data["count"] == 1 and data["sessions"][0]["request_id"] == "r1"
            launched(conn, "r2", at="2026-03-01T10:00:00.000000Z")
            data = await stream.until("running", lambda d: d["count"] == 2, PROC_WAIT_S)
            assert [e["request_id"] for e in data["sessions"]] == ["r2", "r1"]
        finally:
            await stream.close()

    asyncio.run(go())


# --- the round's step, the warning mark and the harnesses found ------------------------------

#: A round's step as a launch row records it, with the role the route leaves out.
STEP = {"round": "billing/billing-export", "stage": "B3", "step": "build", "role": "builder"}


def test_a_launchs_round_step_and_warning_mark_are_its_rows_own(conn):
    launched(conn, "both", values={"model": "opus", "round_step": STEP, "warn_at": "1.5x"},
             at="2026-03-01T10:03:00.000000Z")
    launched(conn, "neither", at="2026-03-01T10:02:00.000000Z")
    launched(conn, "empty", values={"model": "opus", "warn_at": ""},
             at="2026-03-01T10:01:00.000000Z")
    launched(conn, "own-step", values={"round_step": {"round": "billing", "stage": None,
                                                      "step": "plan"}, "warn_at": "30%"},
             at="2026-03-01T10:00:00.000000Z")
    by = {entry["request_id"]: entry for entry in pagehandlers.gather_running()["sessions"]}
    assert by["both"]["round_step"] == {"round": "billing/billing-export", "stage": "B3",
                                        "step": "build"}
    assert by["both"]["warn_at"] == "1.5x"
    assert (by["neither"]["round_step"], by["neither"]["warn_at"]) == (None, None)
    assert by["empty"]["warn_at"] is None
    assert by["own-step"]["round_step"] == {"round": "billing", "stage": None, "step": "plan"}
    assert by["own-step"]["warn_at"] == "30%"
    assert all(list(entry) == ENTRY for entry in by.values())


@pytest.mark.parametrize("broken", [
    "billing", ["billing", "B3"], {"round": "billing"}, {"step": "build"},
    {"round": 3, "step": "build"}, {"round": "billing", "step": None},
])
def test_a_round_step_that_is_no_table_of_texts_reads_as_null(conn, broken):
    launched(conn, "r1", values={"model": "opus", "round_step": broken, "warn_at": "2x"})
    [entry] = pagehandlers.gather_running()["sessions"]
    assert entry["round_step"] is None and entry["warn_at"] == "2x"


def test_a_stage_that_is_no_text_reads_as_null(conn):
    launched(conn, "r1", values={"round_step": {"round": "billing", "stage": 3, "step": "build"}})
    [entry] = pagehandlers.gather_running()["sessions"]
    assert entry["round_step"] == {"round": "billing", "stage": None, "step": "build"}


def test_the_round_step_and_warning_mark_are_declared_plain_nullable_and_no_role():
    entry = page.RUNNING["sessions"].items.items
    step = entry["round_step"]
    assert step.type == "table" and step.nullable and set(step.items) == {"round", "stage", "step"}
    assert step.items["stage"].nullable and not step.items["round"].nullable
    assert all(out.mark is None for out in step.items.values())
    assert entry["warn_at"].type == "string" and entry["warn_at"].nullable
    assert entry["warn_at"].mark is None
    listed = page.RUNNING["installed_harnesses"].items.items
    assert set(listed) == {"harness", "harness_name"}
    assert all(out.mark is None for out in listed.values())


def _stand_ins(where, *names: str) -> None:
    """A program in `where` for each harness of `names`, by the name the core's table
    looks for, so `moxi.harnesses.binary` finds it."""
    from moxi import harnesses

    for name in names:
        program = harnesses.built_in()[name].programs[0] + (".exe" if os.name == "nt" else "")
        path = where / program
        path.write_text("")
        path.chmod(0o755)


def test_the_harnesses_found_follow_the_path_in_the_catalogs_order_kept_a_minute(
        tmp_path, monkeypatch):
    from moxi import harnesses

    monkeypatch.setattr(pagehandlers, "_found", REAL_FOUND)
    monkeypatch.setenv("PATH", str(tmp_path))
    _stand_ins(tmp_path, "grok", "codex", "claude")
    real = harnesses.binary
    asked: list[str] = []

    def binary(name, env=None):
        asked.append(name)
        if name == "copilot":
            raise OSError("a look-up that fails")
        return real(name, env)

    monkeypatch.setattr(harnesses, "binary", binary)
    first_read = pagehandlers.gather_running()["installed_harnesses"]
    assert [one["harness"] for one in first_read] == ["claude", "codex", "grok"]
    assert first_read[0] == {"harness": "claude", "harness_name": "Claude Code"}
    assert sorted(asked) == sorted(pagehandlers.catalog.HARNESSES)
    # A program found within the minute is not looked for: the list is the one kept.
    _stand_ins(tmp_path, "pi")
    asked.clear()
    assert pagehandlers.gather_running()["installed_harnesses"] == first_read
    assert asked == []
    # A minute on, the programs are looked up again.
    kept_at, kept = pagehandlers._installed
    monkeypatch.setattr(pagehandlers, "_installed", (kept_at - pagehandlers.INSTALLED_KEEP_S, kept))
    again = pagehandlers.gather_running()["installed_harnesses"]
    assert [one["harness"] for one in again] == ["claude", "codex", "grok", "pi"]
    assert asked


def test_the_route_holds_its_shape_with_harnesses_found_and_on_an_error(conn, tmp_path,
                                                                        monkeypatch):
    monkeypatch.setattr(pagehandlers, "_found", REAL_FOUND)
    monkeypatch.setenv("PATH", str(tmp_path))
    _stand_ins(tmp_path, "codex")
    launched(conn, "r1", values={"round_step": STEP, "warn_at": "off"})
    status, data, _ = get("/api/running")
    assert status == 200
    assert data["installed_harnesses"] == [{"harness": "codex", "harness_name": "Codex"}]
    [entry] = data["sessions"]
    assert entry["round_step"] == {"round": STEP["round"], "stage": "B3", "step": "build"}
    assert entry["warn_at"] == "off" and "role" not in json.dumps(entry)

    def broken(**_):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(api, "running", broken)
    status, data, _ = get("/api/running")
    assert status == 200 and data["state"] == "error"
    assert data["installed_harnesses"] == [] and data["sessions"] == []


def test_the_topic_carries_the_round_step_the_mark_and_the_harnesses(conn, monkeypatch):
    quick(monkeypatch)
    launched(conn, "r1", values={"round_step": STEP, "warn_at": "1x"})

    async def go():
        stream = Stream(served(), b"topics=running")
        try:
            return await stream.next(PROC_WAIT_S)
        finally:
            await stream.close()

    name, data = asyncio.run(go())
    assert name == "running" and data["installed_harnesses"] == []
    [entry] = data["sessions"]
    assert entry["round_step"]["stage"] == "B3" and entry["warn_at"] == "1x"


def _counted_queries(monkeypatch) -> list[str]:
    """Every statement `api.running` runs on the launch log, as it runs them."""
    real = store.reading
    ran: list[str] = []

    @contextlib.contextmanager
    def reading(**kwargs):
        with real(**kwargs) as conn:
            if conn is not None:
                conn.set_trace_callback(ran.append)
            yield conn

    monkeypatch.setattr(store, "reading", reading)
    return ran


def test_reading_the_round_step_and_mark_makes_no_more_queries(conn, monkeypatch):
    for n in range(3):
        launched(conn, f"r{n}", values={"round_step": STEP, "warn_at": "1x"})
    ran = _counted_queries(monkeypatch)
    assert len(api.running()) == 3
    # One narrow read of the launches that may run, one of the live ones' whole rows and
    # one of their session ids together: three, however many launches there are.
    assert len([one for one in ran if one.lstrip().upper().startswith(("SELECT", "WITH"))]) == 3


# --- one read of the live launches for each rebuild -----------------------------------------


def _counted_candidates(monkeypatch, *, fail_first: bool = False) -> list[int]:
    """Every narrow read of the launches that may run (`store.candidates`), as it runs;
    the first raises when `fail_first`."""
    real = store.candidates
    reads: list[int] = []

    def counted(read_conn):
        reads.append(1)
        if fail_first and len(reads) == 1:
            raise PermissionError(13, "Permission denied")
        return real(read_conn)

    monkeypatch.setattr(store, "candidates", counted)
    return reads


def _still_feed() -> pagehandlers._Feed:
    """A feed whose poller and joiner are stopped before they run, so only the test asks
    it for rebuilds."""
    feed = pagehandlers._Feed(asyncio.get_running_loop())
    feed.task.cancel()
    feed.join_task.cancel()
    return feed


def _shown(feed: pagehandlers._Feed, topic: str) -> list[str]:
    return [entry["request_id"] for entry in feed.topics._values[topic]["sessions"]]


def test_one_rebuild_reads_the_live_launches_once_for_both_topics(conn, monkeypatch):
    launched(conn, "r1", at="2026-03-01T09:00:00.000000Z")
    reads = _counted_candidates(monkeypatch)

    async def go():
        feed = _still_feed()
        try:
            await feed.on_changed()
            assert len(reads) == 1
            assert _shown(feed, "sessions") == _shown(feed, "running") == ["r1"]
            # A join pass's rebuild of `running` takes the rows read last.
            await feed._published()
            assert len(reads) == 1
            launched(conn, "r2", at="2026-03-01T10:00:00.000000Z")
            await feed.on_changed()
            assert len(reads) == 2
            assert _shown(feed, "sessions") == _shown(feed, "running") == ["r2", "r1"]
        finally:
            feed.version.close()

    asyncio.run(go())


def test_a_read_that_raises_is_each_topics_error_and_the_next_reads_again(conn,
                                                                          monkeypatch):
    launched(conn, "r1")
    reads = _counted_candidates(monkeypatch, fail_first=True)
    detail = pagehandlers.UNEXPECTED.format("PermissionError")

    async def go():
        feed = _still_feed()
        try:
            await feed.on_changed()
            assert len(reads) == 1
            sessions = feed.topics._values["sessions"]
            running = feed.topics._values["running"]
            assert (sessions["state"], sessions["detail"], sessions["sessions"]) == (
                "error", detail, [])
            assert running == {"state": "error", "detail": detail, "count": 0,
                               "sessions": [], "installed_harnesses": []}
            await feed.on_changed()
            assert len(reads) == 2
            assert _shown(feed, "sessions") == _shown(feed, "running") == ["r1"]
        finally:
            feed.version.close()

    asyncio.run(go())


def test_the_route_reads_anew_and_shows_a_launch_just_started(conn, monkeypatch):
    monkeypatch.setattr(pagehandlers, "TICK", 3600.0)
    monkeypatch.setattr(pagehandlers, "REGATHER", 3600.0)
    monkeypatch.setattr(pagehandlers, "FIRST_JOIN_WAIT_S", 0.1)
    launched(conn, "r1", at="2026-03-01T09:00:00.000000Z")

    async def go():
        app = served()
        try:
            status, raw = await _send(app, "GET", "/api/running", b"", None)
            assert status == 200
            assert [e["request_id"] for e in json.loads(raw)["sessions"]] == ["r1"]
            # The poller does not rebuild again before the next call.
            launched(conn, "r2", at="2026-03-01T10:00:00.000000Z")
            status, raw = await _send(app, "GET", "/api/running", b"", None)
            assert status == 200
            assert [e["request_id"] for e in json.loads(raw)["sessions"]] == ["r2", "r1"]
        finally:
            feed = pagehandlers._current
            if feed is not None:
                feed.task.cancel()
                feed.join_task.cancel()
                feed.version.close()

    asyncio.run(go())
