"""Declarations the run queue makes after it chooses a rotation entry."""

from __future__ import annotations

import os
import uuid
from types import SimpleNamespace

import pytest
from moxi import config

from moxi_launcher import (agent_names, api, presets, queue, queue_store, rotation, slots,
                           store, targets, tick)


class Room:
    """A usage room that admits every launch."""

    def room(self, harness, rule):
        return {"has_room": True, "wrap": False, "reason": "room", "why": "room"}

    def check_rule(self, harness, rule):
        return []

    def windows(self, harness):
        return ("5h",)


class Launcher:
    """A launch stand-in that runs the real declaration check and row write."""

    def __init__(self) -> None:
        self.requests = []
        self.accepted = []

    def __call__(self, request, *, env=None):
        resolved = presets.resolve(request, env=env)
        name = api.launch_name(resolved)
        check_one = None
        if request.declaration is not None:
            check_one = api._declaration_check(request.declaration, name)
            api._check_declaration(request.declaration, check_one, env)
            self.accepted.append((request.declaration, name))
        self.requests.append(request)
        conn = store.connect(env=env)
        try:
            store.insert(
                conn, request_id=request.request_id, by="queue",
                harness=request.typed["harness"], target=request.typed["target"],
                cwd=request.cwd, values={}, argv=["agent"], env={}, posture="go",
                session_id=None, identity=resolved.identity, scope=resolved.scope,
                preset_kind=resolved.preset_kind, preset_name=resolved.preset_name,
                declaration=request.declaration, declaration_check=check_one)
            targets._on_started(conn, request.request_id, os.getpid())
        finally:
            conn.close()
        return SimpleNamespace(state="started", target=request.typed["target"], reason=None)


@pytest.fixture(autouse=True)
def queue_on(monkeypatch):
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True})
    monkeypatch.setattr(tick, "claude_stable_prefix_supported", lambda: True)


def write_named_entries() -> None:
    path = presets.path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("""\
[seat.worker-a]
harness = "codex"

[seat.worker-b]
harness = "codex"

[rotation.first]
harness = "codex"
preset = "seat.worker-a"
max_running = 1

[rotation.second]
harness = "codex"
preset = "seat.worker-b"
max_running = 1
""")


def add_job(tmp_path, job_id: str, *, by: str = "builder", notify: str | None = None):
    cwd = tmp_path / job_id
    cwd.mkdir()
    brief = tmp_path / f"{job_id}.md"
    brief.write_text("Do the work.\n")
    said = queue.add(
        queue.Asked(brief_file=str(brief), job_id=job_id, harness="codex",
                    work="trial", cwd=str(cwd), caller_cwd=str(tmp_path), by=by,
                    notify=notify),
        comms=False)
    return queue_job(said.data["job"]["job_id"])


def queue_job(job_id: str):
    conn = store.connect()
    try:
        return queue_store.find(conn, job_id)
    finally:
        conn.close()


def declarations():
    conn = store.connect()
    try:
        return store.declarations_log(conn)
    finally:
        conn.close()


def run_tick(launcher: Launcher) -> None:
    tick.tick(room_api=Room(), teller=None, launch=launcher, rounds_api=None,
              check_api=None)


def test_each_lane_gets_a_declaration_for_its_own_name(tmp_path):
    write_named_entries()
    add_job(tmp_path, "one", by="first-actor", notify="queue-lead")
    launcher = Launcher()
    run_tick(launcher)
    first = queue_job("one")
    first_declaration = declarations()[0]
    assert launcher.accepted == [(first_declaration.declaration_id, "worker-a")]
    assert (first_declaration.name, first_declaration.owner, first_declaration.kind,
            first_declaration.actor, first_declaration.request_id) == (
                "worker-a", "queue-lead", "one-off", "first-actor", first.request_id)
    assert first.last_run["declaration"] == first_declaration.declaration_id

    add_job(tmp_path, "two", by="second-actor")
    run_tick(launcher)
    second = queue_job("two")
    second_declaration = declarations()[0]
    assert launcher.accepted[-1] == (second_declaration.declaration_id, "worker-b")
    assert (second_declaration.name, second_declaration.owner,
            second_declaration.actor, second_declaration.request_id) == (
                "worker-b", "second-actor", "second-actor", second.request_id)


def test_a_sequence_name_is_drawn_once_for_the_declaration_and_launch(
        tmp_path, monkeypatch):
    presets.path().parent.mkdir(parents=True, exist_ok=True)
    presets.path().write_text("""\
[project.workers]
harness = "codex"

[rotation.first]
harness = "codex"
preset = "project.workers"
""")
    monkeypatch.setattr(slots, "links", lambda name: name == "comms")
    monkeypatch.setattr(presets, "mode_of",
                        lambda *args, **kwargs: ("exec", False, []))
    names = iter(("workers-lead", "workers-helper"))
    drawn = []

    def next_name(*args, **kwargs):
        name = next(names)
        drawn.append(name)
        return name, True

    monkeypatch.setattr(agent_names, "next_name", next_name)
    add_job(tmp_path, "job")
    launcher = Launcher()

    run_tick(launcher)

    declaration = declarations()[0]
    assert drawn == ["workers-lead"]
    assert launcher.accepted == [(declaration.declaration_id, "workers-lead")]
    assert launcher.requests[0].sequence_identity == "workers-lead"


def test_an_account_resolving_launch_draws_one_sequence_name(
        tmp_path, monkeypatch):
    presets.path().parent.mkdir(parents=True, exist_ok=True)
    presets.path().write_text("""\
[project.workers]
harness = "codex"

[rotation.first]
harness = "codex"
preset = "project.workers"
""")
    config.set_value("moxi", "accounts", [
        {"id": "main", "harness": "codex", "name": "Main",
         "home": str(tmp_path / "accounts" / "main"), "default": True},
    ], by="test")
    monkeypatch.setattr(slots, "links", lambda name: name == "comms")
    monkeypatch.setattr(presets, "mode_of",
                        lambda *args, **kwargs: ("exec", False, []))
    names = iter(("workers-lead", "workers-helper"))
    drawn = []

    def next_name(*args, **kwargs):
        name = next(names)
        drawn.append(name)
        return name, True

    monkeypatch.setattr(agent_names, "next_name", next_name)
    add_job(tmp_path, "job")
    launcher = Launcher()

    run_tick(launcher)

    declaration = declarations()[0]
    assert drawn == ["workers-lead"]
    assert launcher.accepted == [(declaration.declaration_id, "workers-lead")]
    assert launcher.requests[0].sequence_identity == "workers-lead"
    assert launcher.requests[0].account_choice.id == "main"
    assert queue_job("job").last_run["usage_account"] == "main"


def test_an_old_job_declaration_is_ignored_when_another_lane_takes_it(tmp_path):
    write_named_entries()
    add_job(tmp_path, "blocker")
    launcher = Launcher()
    run_tick(launcher)
    job = add_job(tmp_path, "old")
    conn = store.connect()
    try:
        old = store.add_declaration(
            conn, name="worker-a", by="old-script", owner="none", kind="one-off",
            seat=True, new=False)
        queue_store.update(conn, job.seq,
                           settings={**job.settings, "declaration": old.declaration_id})
    finally:
        conn.close()

    run_tick(launcher)
    launched = queue_job("old")
    assert launcher.accepted[-1][1] == "worker-b"
    assert launched.last_run["declaration"] != old.declaration_id
    conn = store.connect()
    try:
        assert store.get_declaration(conn, old.declaration_id).request_id is None
    finally:
        conn.close()


def test_a_continuation_gets_a_new_declaration(tmp_path):
    write_named_entries()
    add_job(tmp_path, "job")
    launcher = Launcher()
    run_tick(launcher)
    job = queue_job("job")
    first_id = job.last_run["declaration"]
    runs = [dict(job.runs[0])]
    runs[0]["end"] = {"outcome": "left"}
    conn = store.connect()
    try:
        queue_store.update(conn, job.seq, expect=("running",), state="continuing",
                           reason="left", runs=runs)
    finally:
        conn.close()

    run_tick(launcher)
    continued = queue_job("job")
    second_id = continued.last_run["declaration"]
    assert second_id != first_id
    assert launcher.accepted[-1] == (second_id, "worker-a")
    assert {row.request_id for row in declarations()} == {
        continued.runs[0]["request_id"], continued.runs[1]["request_id"]}


def test_a_launch_made_again_reuses_its_unused_declaration(tmp_path):
    write_named_entries()
    job = add_job(tmp_path, "job")
    conn = store.connect()
    try:
        kept = store.add_declaration(
            conn, name="worker-a", by=job.actor, owner=job.actor, kind="one-off",
            seat=True, new=True)
        runs = [{"n": 1, "request_id": "request-again", "entry": "first",
                 "harness": "codex", "declaration": kept.declaration_id}]
        queue_store.update(conn, job.seq, state="launching", request_id="request-again",
                           entry="first", runs=runs)
    finally:
        conn.close()

    launcher = Launcher()
    run_tick(launcher)
    assert launcher.accepted == [(kept.declaration_id, "worker-a")]
    assert len(declarations()) == 1
    assert queue_job("job").last_run["declaration"] == kept.declaration_id


def test_a_launch_made_again_replaces_a_declaration_for_another_name(tmp_path):
    write_named_entries()
    job = add_job(tmp_path, "job")
    conn = store.connect()
    try:
        old = store.add_declaration(
            conn, name="worker-b", by=job.actor, owner=job.actor, kind="one-off",
            seat=True, new=True)
        runs = [{"n": 1, "request_id": "request-again", "entry": "first",
                 "harness": "codex", "declaration": old.declaration_id}]
        queue_store.update(conn, job.seq, state="launching", request_id="request-again",
                           entry="first", runs=runs)
    finally:
        conn.close()

    launcher = Launcher()
    run_tick(launcher)
    replacement_id, name = launcher.accepted[0]
    assert name == "worker-a" and replacement_id != old.declaration_id
    conn = store.connect()
    try:
        assert store.get_declaration(conn, old.declaration_id).request_id is None
    finally:
        conn.close()


def test_a_probe_and_an_unnamed_launch_write_no_declaration(tmp_path):
    write_named_entries()
    job = add_job(tmp_path, "probe")
    item = rotation.entry("first", {"harness": "codex", "preset": "seat.worker-a"})
    request = tick.launch_request(job, item, f"probe-{uuid.uuid4()}", first=True)
    assert request.declaration is None
    assert declarations() == []

    presets.path().write_text("[rotation.plain]\nharness = \"codex\"\n")
    launcher = Launcher()
    run_tick(launcher)
    assert launcher.requests[0].declaration is None
    assert declarations() == []
