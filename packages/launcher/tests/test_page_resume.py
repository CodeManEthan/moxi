"""A resume through the launcher's page server: `/api/resume`'s refusals answered before anything
runs, a terminal launch answered with the command to copy, a slot launch resumed by the
detached launch job (a fake spawn) under a new request id, and the job's `resume` act,
with a stand-in launch and through `api.launch` into fake slots."""

from __future__ import annotations

import json
import os
import sqlite3
import stat
import sys
import threading
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest
from moxi import modules, proc
from test_page import get, post
from test_page_launch import Spawned, requested, row

import launcher_fake_slots as fake
import launcher_fake_turns as fake_turns
from launcher_fake_harness import Harness
from moxi_launcher import (api, catalog, first, job, joiner, pagehandlers, presets, resume,
                           slots, store, targets)

TESTS = Path(__file__).resolve().parent
SID = "5f6e7d8c-9b0a-4c1d-8e2f-3a4b5c6d7e8f"
OTHER = "0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d"
#: A start time no running process has, so a row's process reads ended.
ENDED = 1.0
SLOTS_API = slots.api


class Turns:
    """turns' `find`: live for the ids in `live`, raising for the ids in `failing`."""

    def __init__(self, live=(), failing=()):
        self.live, self.failing = set(live), set(failing)

    def find(self, *, session_id=None, pid=None):
        if session_id in self.failing:
            raise OSError("the endpoint did not answer")
        if session_id in self.live:
            return SimpleNamespace(close=lambda: None)
        return None


@pytest.fixture(autouse=True)
def fresh_handlers(monkeypatch):
    """Each test logs each failure class anew; only slots reads as installed, slots and
    turns are not reached unless a test says how, and nothing is spawned unless a test
    says how."""
    monkeypatch.setattr(pagehandlers, "_logged", set())
    monkeypatch.setattr(slots, "links", lambda name: name == "slots")
    monkeypatch.setattr(slots, "api", lambda: None)
    monkeypatch.setattr(first, "turns_api", lambda quiet=False: None)
    fake_turns.hide(monkeypatch)

    def no_spawn(argv, **kw):
        raise AssertionError(f"spawned {argv}")

    monkeypatch.setattr(pagehandlers, "_spawn", no_spawn)


def with_turns(monkeypatch, turns: Turns) -> None:
    monkeypatch.setattr(first, "turns_api", lambda quiet=False: turns)


def with_store(run):
    conn = store.connect()
    try:
        return run(conn)
    finally:
        conn.close()


def seed(request_id="r1", *, target_name="slot", harness="claude", session_id=SID,
         slot="3", live=False, pid=True, identity=None, at=None,
         posture="operator") -> None:
    """A launch in the log, its process ended unless `live`; with no `pid`, none recorded."""
    def insert(conn):
        store.insert(conn, request_id=request_id, by="ann", harness=harness,
                     target=target_name, cwd="/work",
                     values={"model": "opus", "posture": posture},
                     argv=[harness], env={}, posture=posture,
                     session_id=session_id if harness == "claude" else None,
                     slot=slot if target_name == "slot" else None, identity=identity,
                     at=at)
        if harness == "codex" and session_id:
            store.learn_session(conn, request_id, session_id, "sender")
        if pid:
            mine = proc.identity(os.getpid())
            conn.execute("UPDATE launches SET pid = ?, pid_started = ? WHERE request_id = ?",
                         (mine.pid, mine.started if live else ENDED, request_id))
    with_store(insert)


def resumed(body: dict) -> dict:
    status, said = post("/api/resume", body)
    assert status == 200, said
    return said


def refused_code(body: dict) -> str:
    said = resumed(body)
    assert said["command"] is None and said["refused"]["problem"] and said["refused"]["hint"]
    return said["refused"]["code"]


def no_request_files() -> bool:
    runs = targets.request_file("x").parent
    return not runs.exists() or not list(runs.glob("*.request.json"))


# --- the refusals, answered in the route -------------------------------------------------------

def test_a_session_no_launch_holds_is_refused_not_launched():
    assert refused_code({"session": SID}) == "not-launched"
    seed()
    assert refused_code({"session": OTHER}) == "not-launched"
    assert no_request_files()


def test_a_headless_launch_is_refused_with_nothing_to_resume_it_into():
    seed(target_name="headless")
    said = resumed({"session": SID})
    assert said["refused"]["code"] == "headless" and "headless" in said["refused"]["problem"]
    assert said["command"] is None and no_request_files()


def test_a_harness_no_longer_launched_is_refused(monkeypatch):
    seed()
    monkeypatch.setattr(catalog, "HARNESSES", ("codex",))
    assert refused_code({"session": SID}) == "not-catalogued"


def test_a_live_session_is_refused_with_where_to_attach(monkeypatch):
    seed()
    with_turns(monkeypatch, Turns(live={SID}))
    said = resumed({"session": SID})
    assert said["refused"]["code"] == "live"
    assert said["refused"]["hint"] == "attach to it instead: moxi slots attach 3"
    assert no_request_files()


def test_a_live_process_is_refused_without_turns():
    seed(target_name="terminal", live=True)
    said = resumed({"session": SID})
    assert said["refused"]["code"] == "live" and said["command"] is None


def test_a_liveness_that_cant_be_read_is_refused(monkeypatch):
    seed(pid=False)
    with_turns(monkeypatch, Turns(failing={SID}))
    said = resumed({"session": SID})
    assert said["refused"]["code"] == "liveness-unread"
    assert "the endpoint did not answer" in said["refused"]["problem"]


def open_run(request_id="r1") -> None:
    """A relaunch run open on `request_id`'s launch, its job this test's own process."""
    mine = proc.identity(os.getpid())
    with_store(lambda c: store.insert_run(c, kind="relaunch", mode="self",
                                          request_id=request_id, session_id=SID, by="ann",
                                          job=f"proc:{mine.pid}@{mine.started:.6f}"))


@pytest.mark.parametrize("target_name", ["slot", "terminal"])
def test_a_run_under_way_is_refused_run_open_in_the_route(target_name):
    # A relaunch, exit or recycle under way owns the session: the route says so before
    # anything is written or spawned, as the command line's resume does.
    seed(target_name=target_name)
    open_run()
    said = resumed({"session": SID})
    assert said["command"] is None and said["refused"]["code"] == "run-open"
    assert said["refused"]["hint"] == "that run must end first"
    assert no_request_files()


def test_a_run_whose_job_is_gone_does_not_hold_the_resume(monkeypatch):
    monkeypatch.setattr(pagehandlers, "_spawn", Spawned())
    seed()
    with_store(lambda c: store.insert_run(c, kind="relaunch", mode="self", request_id="r1",
                                          session_id=SID, by="ann",
                                          job=f"proc:{os.getpid()}@{ENDED:.6f}",
                                          at="2020-01-01T00:00:00.000000Z"))
    status, _ = post("/api/resume", {"session": SID})
    assert status == 202


def test_an_unexpected_failure_names_only_its_class(monkeypatch):
    def broken(conn, session_id):
        raise RuntimeError("/home/someone/private")

    seed()
    monkeypatch.setattr(store, "resolve", broken)
    said = resumed({"session": SID})
    assert said["refused"]["code"] == "error"
    assert said["refused"]["problem"] == pagehandlers.UNEXPECTED.format("RuntimeError")


# --- a terminal launch: the command to copy ------------------------------------------------------

#: A brief file named from the root, absolute on this system (on Windows, this drive).
W_BRIEF = os.path.abspath("/w/brief.md")


def test_a_terminal_launch_is_answered_with_the_command_to_copy():
    seed(target_name="terminal")
    said = resumed({"session": SID})
    assert said == {"refused": None, "command": f"moxi launcher resume {SID}"}
    assert no_request_files() and with_store(lambda c: len(store.log(c))) == 1


def test_a_terminal_launchs_command_carries_the_brief_or_brief_file():
    seed(target_name="terminal", posture="go")
    said = resumed({"session": SID, "brief": "Carry on, then report."})
    # Quoted as this system's shell reads it back (cmd.exe's double quotes on Windows).
    quoted = ('"Carry on, then report."' if sys.platform == "win32"
              else "'Carry on, then report.'")
    assert said == {"refused": None, "command": f"moxi launcher resume {SID} --brief "
                                                f"{quoted}"}
    said = resumed({"session": SID, "brief_file": W_BRIEF})
    assert said["command"] == f"moxi launcher resume {SID} --brief-file {W_BRIEF}"
    assert no_request_files()


@pytest.mark.parametrize("target_name", ["slot", "terminal"])
@pytest.mark.parametrize("posture, body, code", [
    ("go", {}, "posture-brief"),
    ("go", {"brief": "  "}, "posture-brief"),
    ("go", {"plain": False}, "posture-brief"),
    ("with:lead", {"brief": "Go.", "plain": True}, "posture-brief"),
    ("with:lead", {"brief": "Go."}, "posture-brief"),
    ("go", {"brief": "Go.", "brief_file": W_BRIEF}, "bad-value"),
    ("go", {"brief_file": "brief.md"}, "bad-value"),
])
def test_a_brief_that_doesnt_fit_the_resume_is_refused_in_the_route(target_name, posture,
                                                                     body, code):
    seed(target_name=target_name, posture=posture)
    assert refused_code({"session": SID, **body}) == code
    assert no_request_files() and with_store(lambda c: len(store.log(c))) == 1


def test_a_go_resumes_refusal_says_it_needs_a_brief():
    seed(posture="go")
    refused = resumed({"session": SID})["refused"]
    assert refused["row"] == "brief"
    assert refused["problem"].startswith("posture go needs a brief on a resume")
    assert refused["hint"] == "give the resume --brief or --brief-file"


def test_a_plain_resume_of_a_go_launch_goes_ahead_with_no_brief(monkeypatch):
    """`plain`, which Home's continue sends with an empty box, lets a `go` launch resume
    with no brief: the job's request carries it, and a terminal launch's command to copy
    carries `--plain`."""
    monkeypatch.setattr(pagehandlers, "_spawn", Spawned())
    monkeypatch.setattr(pagehandlers, "_new_request_id", lambda: "r9")
    seed(posture="go")
    status, said = post("/api/resume", {"session": SID, "plain": True})
    assert (status, said) == (202, {"status": "/api/launches?request=r9"})
    assert json.loads(targets.request_file("r9").read_text()) == {
        "act": "resume", "request_id": "r9", "session": SID, "slot": None, "plain": True}
    seed("r2", target_name="terminal", session_id=OTHER, posture="go")
    assert resumed({"session": OTHER, "plain": True}) == {
        "refused": None, "command": f"moxi launcher resume {OTHER} --plain"}


@pytest.mark.parametrize("posture", ["operator", "with:lead"])
def test_a_plain_resume_of_a_terminal_launch_copies_plain_under_any_posture(posture):
    seed(target_name="terminal", posture=posture)
    assert resumed({"session": SID, "plain": True}) == {
        "refused": None, "command": f"moxi launcher resume {SID} --plain"}


def test_a_terminal_launchs_command_with_a_brief_has_no_plain():
    """A brief goes on the command as it is, `plain` or not: `--plain` takes none."""
    seed(target_name="terminal", posture="go")
    said = resumed({"session": SID, "brief": "Go.", "plain": True})
    assert said["command"] == f"moxi launcher resume {SID} --brief Go."
    said = resumed({"session": SID, "brief_file": W_BRIEF, "plain": True})
    assert said["command"] == f"moxi launcher resume {SID} --brief-file {W_BRIEF}"


def test_a_slot_named_for_a_terminal_launch_is_refused():
    seed(target_name="terminal")
    said = resumed({"session": SID, "slot": "4"})
    assert said["refused"]["code"] == "bad-value" and said["refused"]["row"] == "slot"
    assert said["command"] is None and no_request_files()


# --- a Codex launch with a comms name -------------------------------------------------------------

def with_comms(monkeypatch, api_) -> list[int]:
    """comms linked beside slots, its API `api_`; each read of the API is counted."""
    reads = []
    monkeypatch.setattr(slots, "links", lambda name: name in ("slots", "comms"))
    monkeypatch.setattr(presets, "comms_api", lambda: reads.append(1) or api_)
    return reads


def test_a_codex_launch_with_a_comms_name_resumes_when_comms_can(monkeypatch):
    with_comms(monkeypatch, SimpleNamespace(CODEX_RESUME=True))
    seed(target_name="terminal", harness="codex", identity="builder")
    said = resumed({"session": SID})
    assert said == {"refused": None, "command": f"moxi launcher resume {SID}"}


def test_a_codex_launch_with_a_comms_name_and_an_older_comms_is_refused_not_yet(
        monkeypatch):
    with_comms(monkeypatch, SimpleNamespace())
    seed(target_name="terminal", harness="codex", identity="builder")
    said = resumed({"session": SID})
    assert said["refused"]["code"] == "not-yet" and said["command"] is None
    assert "comms' Codex wrapper here can't resume a thread" in said["refused"]["problem"]
    assert said["refused"]["hint"] == "upgrade moxi-comms"
    assert no_request_files()


def test_the_pages_past_sessions_read_comms_once_for_the_list(monkeypatch):
    reads = with_comms(monkeypatch, SimpleNamespace())
    seed("r1", target_name="terminal", harness="codex", identity="builder",
         at="2026-01-01T00:00:00.000000Z")
    seed("r2", target_name="terminal", harness="codex", identity="planner",
         session_id=OTHER, at="2026-01-02T00:00:00.000000Z")
    status, said, _ = get("/api/sessions")
    assert status == 200 and [r["request_id"] for r in said["sessions"]] == ["r2", "r1"]
    for entry in said["sessions"]:
        assert not entry["resumable"] and entry["hint"] == "upgrade moxi-comms"
    assert len(reads) == 1


def test_the_pages_past_sessions_name_each_launchs_project_and_actor():
    seed("r1", at="2026-01-01T00:00:00.000000Z")

    def in_project(conn):
        store.insert(conn, request_id="r2", by="alice", harness="claude", target="slot",
                     cwd="/src/proj-a", values={}, argv=["claude"], env={},
                     posture="operator", session_id=OTHER, slot="2",
                     project_key="proj-a", at="2026-01-02T00:00:00.000000Z")
    with_store(in_project)
    status, said, _ = get("/api/sessions", "limit=20")
    assert status == 200
    assert [(e["request_id"], e["project_key"], e["actor"], e["cwd"])
            for e in said["sessions"]] == [("r2", "proj-a", "alice", "/src/proj-a"),
                                           ("r1", None, "ann", "/work")]


def test_the_pages_past_sessions_can_read_one_launch_by_request():
    seed("r1", session_id=SID, at="2026-01-01T00:00:00.000000Z")
    seed("r2", session_id=OTHER, at="2026-01-02T00:00:00.000000Z")

    _, paged, _ = get("/api/sessions", "limit=1")
    _, requested, _ = get("/api/sessions", "request=r2")
    _, by_session, _ = get("/api/sessions", f"session={OTHER}")

    assert requested["sessions"] == paged["sessions"] == by_session["sessions"]
    entry = requested["sessions"][0]
    assert (entry["session_id"], entry["live"], entry["resumable"]) == (OTHER, False, True)
    # One-entry reads go through resume.entry; resume does not overload "session" for a request id.
    assert not hasattr(resume, "session")


def test_the_pages_past_sessions_unknown_request_is_empty():
    seed()

    status, said, _ = get("/api/sessions", "request=missing")
    assert status == 200 and said["sessions"] == []
    status, blank, _ = get("/api/sessions", "request=%20")
    assert status == 200 and blank["sessions"] == []


@pytest.mark.parametrize("query, prefix", [
    ("request=r1&limit=1", "request is asked alone"),
    ("request=r1&before=2026-01-02T00:00:00.000000Z", "request is asked alone"),
    (f"request=r1&session={SID}", "session is asked alone"),
])
def test_the_pages_past_sessions_request_must_be_alone(query, prefix):
    seed()

    status, said, _ = get("/api/sessions", query)

    assert status == 422 and said["refused"].startswith(prefix)


def test_the_pages_past_sessions_request_keeps_ended_and_live_resumable_values():
    seed("ended", session_id=SID, target_name="terminal")
    seed("live", session_id=OTHER, target_name="terminal", live=True)

    _, ended, _ = get("/api/sessions", "request=ended")
    _, live, _ = get("/api/sessions", "request=live")

    assert (ended["sessions"][0]["live"], ended["sessions"][0]["resumable"]) == (False, True)
    assert (live["sessions"][0]["live"], live["sessions"][0]["resumable"]) == (True, False)


# --- a slot launch: the job ------------------------------------------------------------------------

def test_a_slot_launch_is_resumed_by_the_launch_job_202(monkeypatch):
    spawned = Spawned()
    monkeypatch.setattr(pagehandlers, "_spawn", spawned)
    monkeypatch.setattr(pagehandlers, "_new_request_id", lambda: "r9")
    seed()
    status, said = post("/api/resume", {"session": SID, "slot": " 5 "})
    assert (status, said) == (202, {"status": "/api/launches?request=r9"})
    path = targets.request_file("r9")
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert json.loads(path.read_text()) == {"act": "resume", "request_id": "r9",
                                            "session": SID, "slot": "5"}
    [call] = spawned.calls
    assert call["argv"][-2:] == [job.PAGE, "r9"] and call["detached"] is True
    assert Path(call["argv"][0]).name.startswith("moxi-launcher-job")
    assert call["output"] == targets.run_log("r9")


def test_a_slot_resumes_brief_goes_to_the_job_in_its_request(monkeypatch):
    monkeypatch.setattr(pagehandlers, "_spawn", Spawned())
    monkeypatch.setattr(pagehandlers, "_new_request_id", lambda: "r9")
    seed(posture="go")
    status, _ = post("/api/resume", {"session": SID, "brief": "Carry on."})
    assert status == 202
    assert json.loads(targets.request_file("r9").read_text()) == {
        "act": "resume", "request_id": "r9", "session": SID, "slot": None,
        "brief": "Carry on."}


def test_a_slot_resume_with_no_slot_named_leaves_the_slot_to_the_job(monkeypatch):
    monkeypatch.setattr(pagehandlers, "_spawn", Spawned())
    seed()
    status, said = post("/api/resume", {"session": SID})
    assert status == 202
    request_id = said["status"].rsplit("=", 1)[-1]
    assert json.loads(targets.request_file(request_id).read_text())["slot"] is None


def test_a_second_use_of_the_request_is_409(monkeypatch):
    monkeypatch.setattr(pagehandlers, "_spawn", Spawned())
    monkeypatch.setattr(pagehandlers, "_new_request_id", lambda: "r9")
    seed()
    assert post("/api/resume", {"session": SID})[0] == 202
    # While its request file is there.
    status, said = post("/api/resume", {"session": SID})
    assert (status, said) == (409, {"conflict": pagehandlers.RESUME_USED.format("r9")})
    # And once the job has deleted it and the launch log knows the id.
    targets.request_file("r9").unlink()
    with_store(lambda c: store.add_event(c, store.LAUNCH_REFUSED, {"code": "live"},
                                         request_id="r9"))
    status, said = post("/api/resume", {"session": SID})
    assert status == 409 and not targets.request_file("r9").exists()


def test_a_job_that_did_not_start_leaves_no_request_file(monkeypatch):
    def failing(argv, **kw):
        raise OSError("no such program")

    monkeypatch.setattr(pagehandlers, "_spawn", failing)
    seed()
    said = resumed({"session": SID})
    assert said["refused"]["code"] == targets.SPAWN_FAILED
    assert "OSError" in said["refused"]["problem"] and no_request_files()


# --- the job's resume act ----------------------------------------------------------------------------

class Launch:
    """`api.launch` stood in for: records each request and answers started."""

    def __init__(self):
        self.requests = []

    def __call__(self, request, *, env=None, warn=None):
        self.requests.append(request)
        return SimpleNamespace(line=f"started {request.request_id}", outcome=None,
                               exit_code=0, state="started", reason=None,
                               request_id=request.request_id, session_id=request.session_id,
                               target=request.row.target, slot=request.slot, duplicate=False)


def resume_file(request_id="r9", **data) -> Path:
    return job.write_request(request_id, {"act": "resume", "request_id": request_id,
                                          "session": SID, "slot": None, **data})


def test_the_job_resumes_the_session_under_the_request_id():
    seed()
    path = resume_file(slot="4")
    launch = Launch()
    assert job.run_request("r9", launch=launch) == "started"
    [request] = launch.requests
    assert (request.request_id, request.resume_of, request.session_id) == ("r9", "r1", SID)
    assert request.row.request_id == "r1" and str(request.slot) == "4"
    assert not path.exists()


def test_the_job_hands_the_requests_brief_to_the_resume():
    seed(posture="go")
    resume_file(brief_file=W_BRIEF)
    launch = Launch()
    assert job.run_request("r9", launch=launch) == "started"
    assert (launch.requests[0].brief, launch.requests[0].brief_file) == (None,
                                                                         W_BRIEF)
    resume_file("r10", brief="Carry on.")
    assert job.run_request("r10", launch=launch) == "started"
    assert (launch.requests[1].brief, launch.requests[1].brief_file) == ("Carry on.", None)


def test_the_job_refuses_a_go_resume_with_no_brief():
    seed(posture="go")
    resume_file()
    launch = Launch()
    job.run_request("r9", launch=launch)
    assert launch.requests == []
    assert requested("r9")["refused"]["code"] == "posture-brief"


def test_the_job_resumes_a_go_launch_with_no_brief_when_its_request_is_plain():
    seed(posture="go")
    resume_file(plain=True)
    launch = Launch()
    assert job.run_request("r9", launch=launch) == "started"
    assert (launch.requests[0].brief, launch.requests[0].brief_file) == (None, None)


def test_the_job_without_a_slot_goes_back_to_the_launchs_own():
    seed()
    resume_file()
    launch = Launch()
    assert job.run_request("r9", launch=launch) == "started"
    assert launch.requests[0].slot == "3"


def test_a_session_live_by_the_time_the_job_runs_is_recorded(monkeypatch):
    seed()
    resume_file()
    with_turns(monkeypatch, Turns(live={SID}))
    launch = Launch()
    assert job.run_request("r9", launch=launch) == "refused"
    assert launch.requests == [] and row("r9") is None
    said = requested("r9")
    assert said["launches"] == [] and said["refused"]["code"] == "live"


def test_a_run_under_way_is_recorded_run_open():
    seed()
    open_run()
    resume_file()
    assert job.run_request("r9", launch=Launch()) == "refused"
    assert requested("r9")["refused"]["code"] == "run-open"


def test_the_job_never_resumes_a_terminal_launch():
    # The launch the session belongs to may be a terminal one by the time the job runs.
    seed(target_name="terminal")
    resume_file()
    launch = Launch()
    assert job.run_request("r9", launch=launch) == "refused"
    assert launch.requests == []
    refused = requested("r9")["refused"]
    assert refused["code"] == "not-run" and refused["row"] == "target"
    assert f"moxi launcher resume {SID}" in refused["hint"]


def test_a_resume_request_naming_no_session_is_recorded():
    resume_file(session="")
    assert job.run_request("r9", launch=Launch()) == "refused"
    assert requested("r9")["refused"]["code"] == "not-run"


def test_a_resume_past_its_wait_is_recorded_timed_out():
    release = threading.Event()

    def slow(request, **kw):
        release.wait(30)

    seed()
    path = resume_file()
    try:
        assert job.run_request("r9", wait_s=0.2, launch=slow) == "timed-out"
    finally:
        release.set()
    refused = requested("r9")["refused"]
    assert refused["code"] == "timed-out" and "resume" in refused["problem"]
    assert not path.exists()


def test_an_act_the_job_doesnt_run_is_recorded():
    job.write_request("r9", {"act": "fly", "request_id": "r9"})
    assert job.run_request("r9") == "refused"
    assert requested("r9")["refused"]["code"] == "not-run"


# --- through api.launch, into fake slots ----------------------------------------------------------

@pytest.fixture
def rig(tmp_path, monkeypatch):
    slots_dir = tmp_path / "fake-slots"
    slots_dir.mkdir()
    monkeypatch.setenv(slots.SLOTS_ENV, "launcher_fake_slots")
    monkeypatch.setenv(fake.DIR, str(slots_dir))
    monkeypatch.syspath_prepend(str(TESTS))
    monkeypatch.setattr(slots, "api", SLOTS_API)
    fake.reset()
    script = slots_dir / "script.json"

    def plan(**keys):
        now = json.loads(script.read_text()) if script.exists() else {}
        script.write_text(json.dumps({**now, **keys}))

    return SimpleNamespace(plan=plan, calls=lambda name=None: fake.calls(slots_dir, name))


@pytest.fixture
def harness(tmp_path, monkeypatch) -> Harness:
    return Harness.on_path(tmp_path, monkeypatch)


@pytest.mark.slot_target
def test_a_slot_resume_from_the_page_goes_back_to_its_slot(tmp_path, harness, rig,
                                                           monkeypatch):
    work = tmp_path / "work"
    work.mkdir()
    rig.plan(slots={"3": {"state": "free", "launchable": True}})
    api.launch(api.LaunchRequest(typed={"target": "slot", "slot": "3"}, cwd=str(work),
                                 request_id="r1", session_id=SID, actor="ann"))
    with_store(lambda c: c.execute("UPDATE launches SET pid_started = ? WHERE "
                                   "request_id = 'r1'", (ENDED,)))
    rig.plan(slots={"3": {"state": "ended", "launchable": True}})
    spawned = Spawned(run=True)
    monkeypatch.setattr(pagehandlers, "_spawn", spawned)
    monkeypatch.setattr(pagehandlers, "_new_request_id", lambda: "r2")
    status, said = post("/api/resume", {"session": SID})
    assert (status, said) == (202, {"status": "/api/launches?request=r2"})
    spawned.join()
    [resumed_row] = requested("r2")["launches"]
    assert (resumed_row["resume_of"], resumed_row["session_id"]) == ("r1", SID)
    assert resumed_row["slot"] == "3" and resumed_row["target"] == "slot"
    start = rig.calls("start")[-1]
    assert start["slot"] == 3 and start["argv"][1:3] == ["--resume", SID]
    assert not targets.request_file("r2").exists()
    # The same request run again launches nothing more: the request id is the new launch's.
    resume_file("r2")
    job.run_request("r2")
    assert len(rig.calls("start")) == 2
    assert with_store(lambda c: len(store.log(c))) == 2


@pytest.mark.slot_target
def test_a_plain_resume_of_a_go_launch_from_the_page_starts_with_no_first_turn(
        tmp_path, harness, rig, monkeypatch):
    """Home's continue with an empty box on a `go` session: refused without `plain`, and
    with it resumed into its slot with no brief and no first turn."""
    work = tmp_path / "work"
    work.mkdir()
    rig.plan(slots={"3": {"state": "free", "launchable": True}})
    api.launch(api.LaunchRequest(typed={"target": "slot", "slot": "3", "posture": "go",
                                        "brief": "Build it."},
                                 cwd=str(work), request_id="r1", session_id=SID, actor="ann"))
    with_store(lambda c: c.execute("UPDATE launches SET pid_started = ? WHERE "
                                   "request_id = 'r1'", (ENDED,)))
    rig.plan(slots={"3": {"state": "ended", "launchable": True}})
    assert any("Build it." in word for word in rig.calls("start")[-1]["argv"])
    spawned = Spawned(run=True)
    monkeypatch.setattr(pagehandlers, "_spawn", spawned)
    monkeypatch.setattr(pagehandlers, "_new_request_id", lambda: "r2")
    assert refused_code({"session": SID}) == "posture-brief"
    status, said = post("/api/resume", {"session": SID, "plain": True})
    assert (status, said) == (202, {"status": "/api/launches?request=r2"})
    spawned.join()
    [resumed_row] = requested("r2")["launches"]
    assert (resumed_row["resume_of"], resumed_row["session_id"]) == ("r1", SID)
    start = rig.calls("start")[-1]
    assert start["slot"] == 3 and start["argv"][1:3] == ["--resume", SID]
    # No first turn: the launch's own brief is not sent again, and none was given.
    assert not any("Build it." in word or word.startswith("Brief from launcher")
                   for word in start["argv"]), start["argv"]
    assert with_store(lambda c: store.get(c, "r2")).brief in (None, "")


class Transcripts:
    """sessions' `find` and `window` over one transcript file per session id: `found`
    maps a session id to its file, and a window's records are `records`; `windows`
    counts the window reads, and an id in `failing` raises on `find`."""

    def __init__(self, found, records, failing=()):
        self.found, self.records, self.failing = found, records, set(failing)
        self.looks = []
        self.windows = 0

    def find(self, harness, session_id, *, root=None):
        self.looks.append(session_id)
        if session_id in self.failing:
            raise OSError("the transcripts folder can't be read")
        path = self.found.get(session_id)
        hits = [] if path is None else [SimpleNamespace(
            compressed=False, source=SimpleNamespace(path=path))]
        return SimpleNamespace(hits=hits)

    def window(self, source, *, turns, limit):
        self.windows += 1
        return SimpleNamespace(records=self.records)


def said_message(at_s: float, role="assistant") -> SimpleNamespace:
    return SimpleNamespace(kind="message", reasoning=False, role=role, text="done",
                           time=at_s, injected=False)


@pytest.fixture
def transcripts(monkeypatch, tmp_path):
    """A transcript for `SID` whose newest message was written at 2026-01-03 10:00 UTC,
    none for `OTHER`, and the newest-turn reads of earlier tests forgotten."""
    path = tmp_path / f"{SID}.jsonl"
    path.write_text("{}\n")
    found = Transcripts({SID: path}, [said_message(1767434400.0, role="user"),
                                      said_message(1767434400.0 + 60, role="system")])
    monkeypatch.setattr(joiner, "sessions_api", lambda: found)
    monkeypatch.setattr(joiner, "_last_ats", {})
    return found


def test_the_pages_past_sessions_name_each_launch_and_carry_its_title():
    seed("r1", identity="builder", at="2026-01-01T00:00:00.000000Z")
    seed("r2", session_id=OTHER, at="2026-01-02T00:00:00.000000Z")
    with_store(lambda conn: store.set_title(conn, "r1", "Login rework"))
    _, said, _ = get("/api/sessions")
    by_request = {e["request_id"]: e for e in said["sessions"]}
    assert (by_request["r1"]["name"], by_request["r1"]["title"]) == ("builder", "Login rework")
    assert by_request["r2"]["name"].startswith("work ") and by_request["r2"]["title"] is None


def test_the_pages_past_sessions_return_the_typed_name_and_recorded_scope(transcripts):
    seed("r1", identity="builder")
    with_store(lambda conn: conn.execute("UPDATE launches SET scope = 'alpha' WHERE request_id = 'r1'"))
    transcripts.records.extend([
        SimpleNamespace(kind="marker", marker="title", fields={"source": "custom", "title": "Typed"}),
        SimpleNamespace(kind="marker", marker="title", fields={"source": "ai", "title": "Generated"}),
    ])
    _, said, _ = get("/api/sessions", "session=" + SID)
    entry = said["sessions"][0]
    assert (entry["scope"], entry["title"], entry["typed_name"], entry["name"]) == (
        "alpha", None, "Typed", "builder")
    assert transcripts.windows == 1


def test_the_pages_past_sessions_keep_one_actors_launches_with_a_session():
    seed("r1", at="2026-01-01T00:00:00.000000Z")
    seed("r2", harness="codex", target_name="terminal", session_id=None,
         at="2026-01-02T00:00:00.000000Z")

    def by_alice(conn):
        store.insert(conn, request_id="r3", by="alice", harness="claude", target="slot",
                     cwd="/src/proj-a", values={}, argv=["claude"], env={},
                     posture="operator", session_id=OTHER, slot="2",
                     at="2026-01-03T00:00:00.000000Z")
    with_store(by_alice)

    def listed(query):
        status, said, _ = get("/api/sessions", query)
        assert status == 200 and said["state"] == "up", said
        return [e["request_id"] for e in said["sessions"]]

    assert listed("") == ["r3", "r2", "r1"]
    assert listed("actor=ann") == ["r2", "r1"]
    assert listed("actor=ann&with_session=true") == ["r1"]
    assert listed("with_session=true") == ["r3", "r1"]
    assert listed("actor=nobody") == []


@pytest.mark.parametrize("by", ["ann", None], ids=["mine", "all"])
def test_recent_ranks_an_old_live_launch_and_fills_the_list_past_exclusions(by, transcripts):
    seed("old-live", live=True, at="2025-12-01T00:00:00.000000Z")
    pinned = {f"claude/session-{n}" for n in range(12, 72)}

    def history(conn):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        store.insert(conn, request_id="old-holder", by="ann", harness="claude", target="terminal",
                     cwd="/work", values={}, argv=["claude"], env={}, posture="operator",
                     at=store.stamp(start - timedelta(days=1)), session_id="session-10")
        for n in range(72):
            at = store.stamp(start + timedelta(minutes=n))
            request = f"launch-{n}"
            store.insert(conn, request_id=request, by="sam" if n == 11 else "ann",
                         harness="claude", target="terminal", cwd="/work", values={},
                         argv=["claude"], env={}, posture="operator", at=at,
                         session_id=f"session-{n}", resume_of="old-holder" if n == 10 else None)
            store.add_event(conn, "ended", request_id=request, at=at)

    with_store(history)
    query = {"recent": "true", **({"actor": by} if by is not None else {})}
    status, said, _ = get("/api/sessions", urlencode(query))
    assert status == 200 and said["state"] == "up", said
    assert [entry["request_id"] for entry in said["sessions"]][:2] == ["old-live", "launch-71"]
    assert len(transcripts.looks) == 10

    transcripts.looks.clear()
    status, said, _ = get("/api/sessions", urlencode({**query, "exclude": json.dumps(sorted(pinned))}))
    assert status == 200 and said["state"] == "up", said
    top = 10 if by is not None else 11
    assert [entry["request_id"] for entry in said["sessions"]] == [
        "old-live", *(f"launch-{n}" for n in range(top, top - 9, -1))]
    assert len(transcripts.looks) == 10
    assert not pinned.intersection(f"claude/{sid}" for sid in transcripts.looks)
    assert transcripts.looks.count("session-10") == 1

    # Overlapping upper bounds can leave candidates after the transcript budget.
    with_store(lambda conn: conn.execute("UPDATE events SET at = '2026-01-04T00:00:00.000000Z'"))
    transcripts.looks.clear()
    status, said, _ = get("/api/sessions", urlencode(query))
    assert status == 200 and len(said["sessions"]) == 10
    assert len(transcripts.looks) == 50


def test_the_pages_past_sessions_read_each_sessions_newest_message_once(transcripts):
    seed("r1", at="2026-01-01T00:00:00.000000Z")
    seed("r2", session_id=OTHER, at="2026-01-02T00:00:00.000000Z")
    _, said, _ = get("/api/sessions")
    last = {e["request_id"]: e["last_at"] for e in said["sessions"]}
    # The newest user or assistant message counts; a system record does not.
    assert last == {"r1": "2026-01-03T10:00:00.000Z", "r2": None}
    _, again, _ = get("/api/sessions", "request=r1")
    assert again["sessions"][0]["last_at"] == "2026-01-03T10:00:00.000Z"
    assert transcripts.windows == 1


def test_a_past_sessions_newest_message_is_read_again_once_its_transcript_changes(
        transcripts):
    seed("r1", at="2026-01-01T00:00:00.000000Z")
    get("/api/sessions")
    transcripts.found[SID].write_text("{}\n{}\n")
    transcripts.records = [said_message(1767434400.0 + 3600)]
    _, said, _ = get("/api/sessions")
    assert said["sessions"][0]["last_at"] == "2026-01-03T11:00:00.000Z"
    assert transcripts.windows == 2


def test_the_past_sessions_and_running_joiner_see_a_commit_still_in_the_opencode_wal(
        monkeypatch, tmp_path):
    found = modules.load("sessions", interface=2)
    if not found.ok:
        pytest.skip("sessions is not installed")
    sessions = found.api
    db = sessions.testing.OpenCodeDb(tmp_path)
    monkeypatch.setattr(db, "_later", lambda: None)
    session = db.session()
    session.user("first", at=1767434400.0)
    path = db.write()
    seed("opencode", harness="opencode", target_name="terminal")
    with_store(lambda conn: store.learn_session(conn, "opencode", session.id, "sender"))
    row = with_store(lambda conn: store.get(conn, "opencode"))
    monkeypatch.setattr(joiner, "sessions_api", lambda: sessions)
    monkeypatch.setattr(joiner, "transcripts_root", lambda *a, **kw: path)
    running = SimpleNamespace(row=row, session_id=session.id, request_id=row.request_id)
    kept = joiner.Joiner()

    def newest():
        status, said, _ = get("/api/sessions", "request=opencode")
        assert status == 200 and said["state"] == "up", said
        return said["sessions"][0]["last_at"]

    def joined():
        each = joiner.Pass(kept, deadline=kept.clock() + 10.0, cache=None, env={}, sessions=sessions)
        return joiner.read_activity(each, running)["activity"]["at"]

    with closing(sqlite3.connect(path)) as reader:
        reader.execute("BEGIN")
        reader.execute("SELECT * FROM message").fetchall()
        assert newest() == joined() == "2026-01-03T10:00:00.000Z"
        before = path.stat()
        session.user("second", at=1767438000.0)
        db.write()
        after = path.stat()
        assert (before.st_mtime_ns, before.st_size) == (after.st_mtime_ns, after.st_size)
        assert newest() == joined() == "2026-01-03T11:00:00.000Z"


def test_a_past_session_whose_transcript_is_gone_or_unreadable_has_no_last_activity(
        transcripts):
    seed("r1", at="2026-01-01T00:00:00.000000Z")
    transcripts.found[SID].unlink()
    _, gone, _ = get("/api/sessions")
    transcripts.failing.add(SID)
    _, unreadable, _ = get("/api/sessions")
    assert gone["sessions"][0]["last_at"] is None
    assert unreadable["state"] == "up" and unreadable["sessions"][0]["last_at"] is None


def test_without_sessions_no_past_session_has_a_last_activity(monkeypatch):
    monkeypatch.setattr(joiner, "sessions_api", lambda: None)
    seed("r1", at="2026-01-01T00:00:00.000000Z")
    _, said, _ = get("/api/sessions")
    assert said["sessions"][0]["last_at"] is None
