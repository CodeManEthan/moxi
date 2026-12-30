"""The listeners turns calls, against session events shaped like turns' `SessionEvent`:
the claim, the ready recorder, the Codex seat listener and the handoff lines, a session
started from inside a launched one among them."""

from __future__ import annotations

import ast
import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import modules, proc
from moxi.paths import Layout
from moxi_dev.testing import PROC_WAIT_S, wait_for

from moxi_launcher import (
    firing, first, handoff_prompt, handoffs, keepwarm, listen_acp, listen_children,
    listen_codex, listen_handoff, listen_ready, listeners, notices, previous, queue_store,
    round_step, store, tick,
)
from moxi_launcher.compose import common

CLAUDE_ID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
CLEARED_ID = "9a8b7c6d-1111-4222-8333-444455556666"
NESTED_ID = "00000000-aaaa-4bbb-8ccc-dddddddddddd"
THREAD_ID = "thr-0001"
PARENT = "1000@1.000000"
NESTED = "2000@2.000000"
#: This test process, named as an endpoint: one whose process is alive.
LIVE = f"{os.getpid()}@{proc.identity(os.getpid()).started:.6f}"
#: The launch's own `claude` in these tests: this test process, by pid and start time.
SEAT = proc.identity(os.getpid())
#: A replacing endpoint of the launched session.
NEW = "3000@3.000000"


@dataclass
class Event:
    """A session event as turns hands one to a listener."""

    event: str
    harness: str
    session_id: str | None
    env: dict[str, str] = field(default_factory=dict)
    source: str | None = None
    reason: str | None = None
    record_path: str | None = None
    acp_initialize: dict | None = None
    interaction: dict | None = None


@pytest.fixture(autouse=True)
def without_notes(monkeypatch):
    """notes not installed, whatever this environment holds: these tests mean the launcher
    alone, with its handoffs in the launcher's own folder."""
    real = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name != "notes" and real(name))


@pytest.fixture(autouse=True)
def projects_never_read(monkeypatch):
    """Every listener test fails if the code asks for projects: a listener takes the
    project key from the launch row and has no time for a projects read. The rule binds
    the launcher's own code. With notes installed, the handoff listener asks notes for its
    folder, and notes' answer may read projects: that read counts in notes' own start
    cost, so the tests with notes present use `stand_in_notes`, whose answer reads
    nothing."""
    asked = []
    real_available, real_load = modules.available, modules.load

    def available(name):
        if name == "projects":
            asked.append(("available", name))
        return real_available(name)

    def load(name, *, interface=None):
        if name == "projects":
            asked.append(("load", name))
        return real_load(name, interface=interface)

    monkeypatch.setattr(modules, "available", available)
    monkeypatch.setattr(modules, "load", load)
    yield
    assert asked == [], "a listener asked for projects"


@pytest.fixture
def endpoint(monkeypatch):
    """Which endpoint process the next event comes from, and that endpoint's parent
    process: the launched session's endpoint by default, its parent unknown. `use(name,
    parent)` names another; a replacing endpoint of the launched session passes
    `parent=SEAT`."""
    current = {"id": PARENT, "parent": None}
    monkeypatch.setattr(listeners, "endpoint_id", lambda: current["id"])
    monkeypatch.setattr(listeners, "endpoint_parent", lambda: current["parent"])

    def use(name, parent=None):
        current["id"], current["parent"] = name, parent
    return use


def ended(ident: proc.ProcId) -> None:
    """Wait until the process `ident` names reads as ended. On Windows a process killed
    and waited for can still read alive for a moment under load, until the system has let
    it go."""
    wait_for(lambda: not proc.alive(ident), PROC_WAIT_S,
             what=f"pid {ident.pid} to read as ended")


@pytest.fixture
def dead() -> str:
    """An endpoint name whose process has ended: a child's pid and start time, read while
    it ran."""
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        ident = proc.identity(child.pid)
    finally:
        child.kill()
        child.wait()
    assert ident is not None
    ended(ident)
    return f"{ident.pid}@{ident.started:.6f}"


@pytest.fixture(autouse=True)
def overlap_drained():
    """Each test starts with no wait for a held endpoint under way and no id remembered
    from a `load`, and ends once the wait it started, if any, has handled or dropped its
    queue."""
    listen_ready._drainer = None
    listen_ready._load_added = None
    yield
    if listen_ready._drainer is not None:
        listen_ready._drainer.join(timeout=10)
        assert not listen_ready._drainer.is_alive()
    assert listen_ready._queue == []


def drained():
    """Wait for the overlap wait under way to finish."""
    assert listen_ready._drainer is not None
    listen_ready._drainer.join(timeout=10)


@pytest.fixture
def sibling():
    """A live endpoint of the launched session that a replacing one is a sibling of: a
    child of this test process, which plays the launch's `claude`. `.end()` ends it."""
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    ident = proc.identity(child.pid)

    def end():
        child.kill()
        child.wait()
        ended(ident)
    yield SimpleNamespace(name=f"{ident.pid}@{ident.started:.6f}", end=end)
    end()


@pytest.fixture
def conn():
    conn = store.connect()
    yield conn
    conn.close()


def stamp(request_id, **more):
    return {"MOXI_LAUNCHER_REQUEST": request_id, **more}


def launch_claude(conn, request_id="r1", **overrides):
    args = {"request_id": request_id, "by": "someone", "harness": "claude",
            "target": "slot", "cwd": "/work", "values": {"mode": "interactive"},
            "argv": ["claude"], "env": stamp(request_id), "posture": "operator",
            "session_id": CLAUDE_ID, "preset_kind": "seat", "preset_name": "lead"}
    args.update(overrides)
    return store.insert(conn, **args).row


def launch_codex(conn, request_id="c1", mode="host", values=None, **overrides):
    args = {"request_id": request_id, "by": "someone", "harness": "codex",
            "target": "slot", "cwd": "/work", "values": {"mode": mode, **(values or {})},
            "argv": ["moxi-turns-codex-host"], "env": stamp(request_id), "posture": "go",
            "preset_kind": "seat", "preset_name": "builder"}
    args.update(overrides)
    return store.insert(conn, **args).row


def seated(conn, request_id="r1"):
    """Record this test process as the launch's own process, its `claude`."""
    store.set_facts(conn, request_id, pid=SEAT.pid, pid_started=SEAT.started)


def load(harness, session_id, request_id, **env):
    return Event("load", harness, session_id, stamp(request_id, **env))


def ready(harness, session_id, request_id, source="startup", **env):
    return Event("ready", harness, session_id, stamp(request_id, **env), source=source)


def start(harness, session_id, request_id, source="startup", **env):
    return Event("start", harness, session_id, stamp(request_id, **env), source=source)


# -- the registration ----------------------------------------------------------------------


def test_the_registration_names_its_rows_in_answer_order():
    assert listeners.LISTENERS == (
        (("ready", "gone", "load"), "moxi_launcher.listen_ready:observe"),
        (("start",), "moxi_launcher.listen_codex:answer"),
        (("start",), "moxi_launcher.listen_handoff:answer"),
        (("stop",), "moxi_launcher.listen_handoff:hold"),
        (("ready", "load", "turn", "gone"), "moxi_launcher.listen_handoff:describe"),
        (("start",), "moxi_launcher.listen_children:start"),
        (("prompt",), "moxi_launcher.handoff_prompt:on_prompt"),
        (("prompt",), "moxi_launcher.listen_children:prompt",
         {"wait_ms": "moxi_launcher.listen_children:wait_ms",
          "recent_turns": "moxi_launcher.listen_children:recent_turns_wanted"}),
        (("after-tool",), "moxi_launcher.listen_children:after_tool",
         {"reply_text": "moxi_launcher.listen_children:reply_text_wanted"}),
        (("after-tool",), "moxi_launcher.listen_children:remind_after_tool",
         {"floor": "moxi_launcher.listen_children:remind_floor"}),
        (("turn",), "moxi_launcher.listen_children:turn",
         {"reply_text": "moxi_launcher.listen_children:reply_text_wanted"}),
        (("invocation",), "moxi_launcher.listen_children:invocation"),
        (("after-tool",), "moxi_launcher.listen_status:after_tool",
         {"floor": "moxi_launcher.listen_status:floor"}),
        (("gone",), "moxi_launcher.listen_children:gone"),
        (("ready", "interaction"), "moxi_launcher.listen_acp:observe"),
        (("ready",), "moxi_launcher.writing_rules:on_ready"),
    )
    for _, target, *options in listeners.LISTENERS:
        for named in (target, *(options[0].values() if options else ())):
            module_name, _, attr = named.partition(":")
            module = __import__(module_name, fromlist=[attr])
            assert callable(getattr(module, attr))


def handoff_mark(conn, *, at="2026-01-01T01:00:00.000000Z"):
    run = store.insert_run(conn, kind=keepwarm.KIND, mode=handoff_prompt.MODE,
                           request_id="r1", session_id=CLAUDE_ID, by=store.LAUNCHER,
                           turn_number=4, at=at)
    store.add_run_event(conn, run.run_id, handoff_prompt.PROMPT, at=run.created_at)
    store.end_run(conn, run.run_id, handoff_prompt.PROMPTED)
    return store.get_run(conn, run.run_id)


@pytest.mark.parametrize("own,by,senders,opens,lifts", [
    (True, None, None, True, True),
    (True, None, None, False, True),
    (False, "notes", (), True, True),
    (False, "comms", ("worker@scope",), True, True),
    (False, "comms", ("console", "worker@scope"), True, True),
    (False, "comms", ("console", "console"), True, False),
    (False, "comms", (), True, False),
    (False, "launcher", ("worker@scope",), True, False),
    (False, None, (), True, False),
    (False, None, None, True, False),
], ids=["own", "own-during-handoff", "other-module", "mail-after-handoff",
        "mixed-mail", "launcher-notices", "mail-without-senders", "launcher",
        "unnamed-delivery", "harness-turn"])
def test_handoff_prompt_mark_lifts_once_for_new_work(
        conn, endpoint, own, by, senders, opens, lifts):
    launch_claude(conn)
    mark = handoff_mark(conn)
    event = SimpleNamespace(event="prompt", harness="claude", session_id=CLAUDE_ID,
                            env=stamp("r1"), own=own, delivery_by=by,
                            delivery_senders=senders, opens=opens)
    handoff_prompt.on_prompt(event)
    handoff_prompt.on_prompt(event)
    recorded = [event for event in store.events(conn, "r1")
                if event.kind == handoff_prompt.LIFTED]
    assert handoff_prompt.standing_mark(conn, CLAUDE_ID) == (None if lifts else mark)
    assert [event.detail for event in recorded] == ([{"run_id": mark.run_id}] if lifts else [])
    if lifts:
        assert recorded[0].session_id == CLAUDE_ID


def test_steered_mail_lifts_only_if_it_opens_a_later_prompt(conn, endpoint):
    launch_claude(conn)
    mark = handoff_mark(conn)
    event = SimpleNamespace(event="turn", harness="claude", session_id=CLAUDE_ID,
                            env=stamp("r1"), own=False, delivery_by="comms",
                            delivery_senders=("worker@scope",))
    # An in-turn steer raises no prompt event. Held-over mail raises its own.
    handoff_prompt.on_prompt(event)
    assert handoff_prompt.standing_mark(conn, CLAUDE_ID) == mark
    event.event = "prompt"
    handoff_prompt.on_prompt(event)
    assert handoff_prompt.standing_mark(conn, CLAUDE_ID) is None


def test_a_lift_does_not_apply_to_the_next_mark(conn, endpoint, monkeypatch):
    launch_claude(conn)
    handoff_mark(conn)
    monkeypatch.setattr(store, "now", lambda: "2026-01-01T02:00:00.000000Z")
    handoff_prompt.on_prompt(SimpleNamespace(event="prompt", harness="claude",
                                            session_id=CLAUDE_ID, env=stamp("r1"), own=True))
    assert handoff_prompt.standing_mark(conn, CLAUDE_ID) is None
    mark = handoff_mark(conn, at="2026-01-01T03:00:00.000000Z")
    assert handoff_prompt.standing_mark(conn, CLAUDE_ID) == mark


def test_a_prompt_without_a_mark_or_from_a_nested_endpoint_writes_no_lift(conn, endpoint):
    launch_claude(conn)
    event = SimpleNamespace(event="prompt", harness="claude", session_id=CLAUDE_ID,
                            env=stamp("r1"), own=True)
    handoff_prompt.on_prompt(event)
    mark = handoff_mark(conn)
    endpoint(NESTED)
    handoff_prompt.on_prompt(event)
    assert handoff_prompt.standing_mark(conn, CLAUDE_ID) == mark
    assert all(event.kind != handoff_prompt.LIFTED for event in store.events(conn, "r1"))


def test_handoff_mark_follows_the_session_id(conn, endpoint):
    row = launch_claude(conn, at="2026-01-01T00:00:00.000000Z")
    mark = handoff_mark(conn)
    listen_ready.observe(ready("claude", CLAUDE_ID, row.request_id, source="compact"))
    assert handoff_prompt.standing_mark(conn, CLAUDE_ID) == mark
    listen_ready.observe(ready("claude", CLEARED_ID, row.request_id, source="clear"))
    assert handoff_prompt.standing_mark(conn, CLEARED_ID) is None
    launch_claude(conn, "r2", session_id=NESTED_ID, relaunch_of=row.request_id,
                  brief="Continue.")
    assert handoff_prompt.standing_mark(conn, NESTED_ID) is None
    assert handoff_prompt.standing_mark(conn, CLAUDE_ID) == mark


def test_a_later_plain_resume_does_not_restore_a_mark_lifted_by_a_brief(conn):
    launch_claude(conn, at="2026-01-01T00:00:00.000000Z")
    handoff_mark(conn)
    launch_claude(conn, "r2", resume_of="r1", brief="New work.",
                  at="2026-01-01T02:00:00.000000Z")
    launch_claude(conn, "r3", resume_of="r2", at="2026-01-01T03:00:00.000000Z")
    assert store.resolve(conn, CLAUDE_ID).request_id == "r3"
    assert handoff_prompt.standing_mark(conn, CLAUDE_ID) is None


def test_real_work_also_ends_the_keep_warm_nudge_count(conn, endpoint):
    launch_claude(conn)
    run = store.insert_run(conn, kind=keepwarm.KIND, mode="ask", request_id="r1",
                           session_id=CLAUDE_ID, by=store.LAUNCHER, turn_number=4,
                           at="2026-01-01T00:00:00.000000Z")
    store.end_run(conn, run.run_id, "nudged", word="director")
    handoff_mark(conn)
    assert [r.run_id for r in keepwarm.run_of_nudges(conn, "r1", CLAUDE_ID, 5)] == [run.run_id]
    handoff_prompt.on_prompt(SimpleNamespace(event="prompt", harness="claude",
                                            session_id=CLAUDE_ID, env=stamp("r1"), own=True))
    assert keepwarm.run_of_nudges(conn, "r1", CLAUDE_ID, 6) == []


def test_launcher_deliveries_leave_the_mark_and_start_no_helper(conn, endpoint, monkeypatch):
    results = pytest.importorskip("moxi_turns.results")
    row = launch_claude(conn, values={"children": [
        {"name": "helper", "trigger": "prompt-submit", "trigger_prompts": "own-and-deliveries"},
    ]})
    mark = handoff_mark(conn)
    started = []
    monkeypatch.setattr(firing, "start", lambda job, **kw: started.append(job))

    class Session:
        def deliver(self, text, *, by=None, senders=(), **options):
            event = results.SessionEvent("prompt", "claude", CLAUDE_ID, env=stamp(row.request_id),
                                         text=text, own=False, delivery_by=by,
                                         delivery_senders=tuple(senders), opens=True)
            handoff_prompt.on_prompt(event)
            assert listen_children.prompt(event) is None
            return SimpleNamespace(wait_started=lambda timeout_s: SimpleNamespace(KIND="started"))

    session = Session()
    assert keepwarm.delivered(session, "nudge", 4, ref="nudge").outcome == "nudged"
    assert notices.note(conn, mark, session, wait_s=1)
    verdict, refused = handoff_prompt._deliver(session, mark, "handoff prompt")
    assert verdict.outcome == handoff_prompt.PROMPTED and not refused
    assert started == []
    assert handoff_prompt.standing_mark(conn, CLAUDE_ID) == mark
    own = results.SessionEvent("prompt", "claude", CLAUDE_ID, env=stamp(row.request_id),
                               text="new work", own=True, opens=True)
    listen_children.prompt(own)
    assert len(started) == 1


def test_the_registration_module_imports_only_the_standard_library():
    source = Path(listeners.__file__).read_text(encoding="utf-8")
    top = [node for node in ast.parse(source).body
           if isinstance(node, (ast.Import, ast.ImportFrom))]
    names = {alias.name for node in top if isinstance(node, ast.Import)
             for alias in node.names}
    names |= {node.module for node in top if isinstance(node, ast.ImportFrom)}
    assert names <= {"__future__", "os", "threading", "collections.abc"}
    assert not any(isinstance(node, ast.ImportFrom) and node.level for node in top)


def test_the_launcher_registers_in_the_turns_listener_group():
    entries = [e for e in modules.extensions("moxi.turns.listeners") if e.module == "launcher"]
    assert [(e.name, e.target) for e in entries] == [("launcher", "moxi_launcher.listeners")]


def test_the_endpoint_is_named_once_by_its_pid_and_start_time():
    first = listeners.endpoint_id()
    assert first.startswith(f"{__import__('os').getpid()}@")
    assert listeners.endpoint_id() == first


def test_the_endpoint_parent_is_read_once_by_its_pid_and_start_time(monkeypatch):
    first = listeners.endpoint_parent()
    assert first == proc.identity(os.getppid())
    monkeypatch.setattr(proc, "identity", lambda pid: None)
    assert listeners.endpoint_parent() == first


# -- the claim and the ready recorder ------------------------------------------------------


def takeovers(conn, request_id="r1"):
    return [(event.session_id, event.detail) for event in store.events(conn, request_id)
            if event.kind == "session-took-over"]


def test_a_claude_ready_claims_its_launch_and_records_ready(conn, endpoint):
    launch_claude(conn)
    listen_ready.observe(ready("claude", CLAUDE_ID, "r1"))
    row = store.get(conn, "r1")
    assert (row.endpoint, row.state) == (PARENT, "ready")
    assert store.session_ids(conn, "r1") == [(CLAUDE_ID, "minted")]
    assert takeovers(conn) == [(CLAUDE_ID, {"left": None, "start": True})]


@pytest.mark.parametrize("target", ["terminal", "slot"])
@pytest.mark.parametrize("recorder_first", [True, False], ids=["recorder-first", "sender-first"])
def test_a_launch_with_a_brief_records_one_start_in_either_ready_order(
        conn, endpoint, target, recorder_first):
    launch_claude(conn, target=target, brief="Read the brief.")
    store.set_state(conn, "r1", "started")
    assert takeovers(conn) == []
    event = ready("claude", CLAUDE_ID, "r1")
    delivery = SimpleNamespace(wait_started=lambda timeout: SimpleNamespace(KIND="started"))
    session = SimpleNamespace(session_id=CLAUDE_ID, deliver=lambda *a, **k: delivery)
    turns = SimpleNamespace(wait_ready=lambda **kwargs: session)

    def send():
        outcome = first.send(conn, "r1", turns=turns, ready_wait_s=0, first_wait_s=0)
        assert outcome.outcome == "sent"

    expected = [(CLAUDE_ID, {"left": None, "start": True})]
    if recorder_first:
        listen_ready.observe(event)
        assert takeovers(conn) == expected
        send()
    else:
        send()
        assert takeovers(conn) == expected
        listen_ready.observe(event)
    assert takeovers(conn) == expected


def test_ready_records_id_changes_including_resumes_to_known_ids(conn, endpoint):
    launch_claude(conn)
    launch_claude(conn, "other", session_id=NESTED_ID)
    listen_ready.observe(load("claude", CLAUDE_ID, "r1"))
    assert takeovers(conn) == []
    listen_ready.observe(ready("claude", CLAUDE_ID, "r1"))
    listen_ready.observe(load("claude", CLEARED_ID, "r1"))
    assert takeovers(conn) == [(CLAUDE_ID, {"left": None, "start": True})]
    listen_ready.observe(ready("claude", CLEARED_ID, "r1", source="clear"))
    listen_ready.observe(ready("claude", CLEARED_ID, "r1", source="clear"))
    listen_ready.observe(ready("claude", CLAUDE_ID, "r1", source="resume"))
    listen_ready.observe(ready("claude", NESTED_ID, "r1", source="resume"))
    assert store.session_ids(conn, "r1") == [(CLAUDE_ID, "minted"), (CLEARED_ID, "clear")]
    assert takeovers(conn) == [
        (CLAUDE_ID, {"left": None, "start": True}),
        (CLEARED_ID, {"left": CLAUDE_ID, "start": False}),
        (CLAUDE_ID, {"left": CLEARED_ID, "start": False}),
        (NESTED_ID, {"left": CLAUDE_ID, "start": False}),
    ]
    assert takeovers(conn, "other") == []


def test_a_ready_that_cannot_record_its_event_rolls_back_the_id_and_state(
        conn, endpoint, monkeypatch):
    launch_codex(conn)

    def fail(*args, **kwargs):
        raise RuntimeError("event write failed")

    monkeypatch.setattr(store, "add_event", fail)
    with pytest.raises(RuntimeError, match="event write failed"):
        listen_ready.observe(ready("codex", THREAD_ID, "c1"))
    row = store.get(conn, "c1")
    assert (row.session_id, row.state) == (None, "spawning")
    assert store.session_ids(conn, "c1") == []


def test_a_clear_and_a_compaction_add_their_ids_to_the_launch(conn, endpoint):
    launch_claude(conn)
    listen_ready.observe(ready("claude", CLAUDE_ID, "r1"))
    listen_ready.observe(ready("claude", CLEARED_ID, "r1", source="clear"))
    listen_ready.observe(ready("claude", "c0mpact-id", "r1", source="compact"))
    assert store.session_ids(conn, "r1") == [
        (CLAUDE_ID, "minted"), (CLEARED_ID, "clear"), ("c0mpact-id", "compact")]
    found = store.resolve(conn, CLEARED_ID)
    assert found.request_id == "r1" and found.newest_session_id == "c0mpact-id"
    assert store.get(conn, "r1").session_id == CLAUDE_ID


def test_a_ready_keeps_its_record_path_with_its_session_id(conn, endpoint):
    launch_claude(conn)
    first = Event("ready", "claude", CLAUDE_ID, stamp("r1"), source="startup",
                  record_path="/sessions/one.jsonl")
    listen_ready.observe(first)
    listen_ready.observe(first)
    listen_ready.observe(Event("ready", "claude", CLEARED_ID, stamp("r1"), source="clear",
                               record_path="/sessions/two.jsonl"))
    listen_ready.observe(ready("claude", CLEARED_ID, "r1", source="clear"))
    assert listen_ready.recorded_path(conn, "r1", CLAUDE_ID) == "/sessions/one.jsonl"
    assert listen_ready.recorded_path(conn, "r1", CLEARED_ID) == "/sessions/two.jsonl"
    assert listen_ready.recorded_path(conn, "r1", "never-seen") is None
    kept = [e for e in store.events(conn, "r1") if e.kind == listen_ready.RECORD_EVENT]
    assert len(kept) == 2


def test_a_nested_claude_session_gets_no_claim_no_ids_and_no_state(conn, endpoint):
    launch_claude(conn)
    listen_ready.observe(ready("claude", CLAUDE_ID, "r1"))
    store.set_state(conn, "r1", "sending")
    before = store.events(conn, "r1")
    endpoint(NESTED)
    listen_ready.observe(ready("claude", NESTED_ID, "r1"))
    listen_ready.observe(Event("gone", "claude", NESTED_ID, stamp("r1"), reason="exited"))
    row = store.get(conn, "r1")
    assert (row.endpoint, row.state) == (PARENT, "sending")
    assert store.session_ids(conn, "r1") == [(CLAUDE_ID, "minted")]
    assert store.resolve(conn, NESTED_ID) is None
    assert store.events(conn, "r1") == before


def test_a_nested_session_cannot_claim_even_before_the_parent(conn, endpoint):
    launch_claude(conn)
    endpoint(NESTED)
    listen_ready.observe(ready("claude", NESTED_ID, "r1"))
    assert store.get(conn, "r1").endpoint is None
    endpoint(PARENT)
    listen_ready.observe(ready("claude", CLAUDE_ID, "r1"))
    assert store.get(conn, "r1").endpoint == PARENT


def test_a_second_endpoint_with_the_minted_id_does_not_take_the_launch_while_the_first_lives(
        conn, endpoint):
    launch_claude(conn)
    endpoint(LIVE)
    listen_ready.observe(ready("claude", CLAUDE_ID, "r1"))
    before = store.events(conn, "r1")
    endpoint(NESTED)
    listen_ready.observe(ready("claude", CLAUDE_ID, "r1", source="resume"))
    listen_ready.observe(ready("claude", CLEARED_ID, "r1", source="clear"))
    assert store.get(conn, "r1").endpoint == LIVE
    assert store.session_ids(conn, "r1") == [(CLAUDE_ID, "minted")]
    assert store.events(conn, "r1") == before


def test_a_replaced_endpoint_then_a_clear_moves_the_claim_by_parent(conn, endpoint, dead):
    # Claude Code replaced the endpoint (its plugins reloaded), then the session was
    # cleared: the clear's id is one the launch never knew.
    launch_claude(conn)
    seated(conn)
    endpoint(dead)
    listen_ready.observe(ready("claude", CLAUDE_ID, "r1"))
    endpoint(NEW, parent=SEAT)
    listen_ready.observe(ready("claude", CLEARED_ID, "r1", source="clear"))
    assert store.get(conn, "r1").endpoint == NEW
    [started, moved, cleared] = store.events(conn, "r1")
    assert started.kind == cleared.kind == store.SESSION_TOOK_OVER
    assert (moved.kind, moved.session_id) == (store.RECLAIMED, CLEARED_ID)
    assert moved.detail == {"endpoint": NEW, "was": dead, "by": "parent"}
    assert store.session_ids(conn, "r1") == [(CLAUDE_ID, "minted"), (CLEARED_ID, "clear")]
    found = store.resolve(conn, CLEARED_ID)
    assert found.request_id == "r1" and found.newest_session_id == CLEARED_ID


def test_a_replacing_endpoint_load_moves_the_claim_and_writes_no_state(conn, endpoint, dead):
    launch_claude(conn)
    seated(conn)
    assert store.claim(conn, "r1", harness="claude", session_id=CLAUDE_ID,
                       endpoint=dead) is not None
    endpoint(NEW, parent=SEAT)
    listen_ready.observe(load("claude", CLAUDE_ID, "r1"))
    row = store.get(conn, "r1")
    assert (row.endpoint, row.state) == (NEW, "spawning")
    assert [(e.kind, e.detail) for e in store.events(conn, "r1")] == [
        (store.RECLAIMED, {"endpoint": NEW, "was": dead, "by": "parent"})]
    assert store.session_ids(conn, "r1") == [(CLAUDE_ID, "minted")]


@pytest.mark.parametrize("session_id", [CLAUDE_ID, CLEARED_ID, NESTED_ID])
def test_a_nested_endpoint_never_takes_a_held_launch_whatever_id_it_names(
        conn, endpoint, dead, session_id):
    # A session started from inside the launched one: its endpoint's parent is the nested
    # `claude`, another process, even after the launch's own endpoint has ended.
    launch_claude(conn)
    seated(conn)
    endpoint(dead)
    listen_ready.observe(ready("claude", CLAUDE_ID, "r1"))
    listen_ready.observe(ready("claude", CLEARED_ID, "r1", source="clear"))
    before = store.events(conn, "r1")
    endpoint(NESTED, parent=proc.identity(os.getppid()))
    listen_ready.observe(load("claude", session_id, "r1"))
    listen_ready.observe(ready("claude", session_id, "r1", source="resume"))
    listen_ready.observe(ready("claude", NESTED_ID, "r1", source="clear"))
    assert store.get(conn, "r1").endpoint == dead
    assert store.events(conn, "r1") == before
    assert store.session_ids(conn, "r1") == [(CLAUDE_ID, "minted"), (CLEARED_ID, "clear")]
    assert store.resolve(conn, NESTED_ID) is None


def test_an_endpoint_whose_parent_is_unknown_never_takes_a_held_launch(conn, endpoint, dead):
    launch_claude(conn)
    seated(conn)
    endpoint(dead)
    listen_ready.observe(ready("claude", CLAUDE_ID, "r1"))
    endpoint(NEW)
    listen_ready.observe(load("claude", CLAUDE_ID, "r1"))
    assert store.get(conn, "r1").endpoint == dead


def test_a_reused_pid_never_moves_the_claim(conn, endpoint, dead):
    # The parent has the launch's pid but started at another time: another process.
    launch_claude(conn)
    seated(conn)
    endpoint(dead)
    listen_ready.observe(ready("claude", CLAUDE_ID, "r1"))
    before = store.events(conn, "r1")
    endpoint(NEW, parent=proc.ProcId(SEAT.pid, SEAT.started + 30))
    listen_ready.observe(load("claude", CLAUDE_ID, "r1"))
    listen_ready.observe(ready("claude", CLEARED_ID, "r1", source="clear"))
    assert store.get(conn, "r1").endpoint == dead
    assert store.events(conn, "r1") == before


def test_a_row_with_no_pid_started_never_moves(conn, endpoint, dead):
    launch_claude(conn)
    store.set_facts(conn, "r1", pid=SEAT.pid)
    endpoint(dead)
    listen_ready.observe(ready("claude", CLAUDE_ID, "r1"))
    before = store.events(conn, "r1")
    endpoint(NEW, parent=SEAT)
    listen_ready.observe(load("claude", CLAUDE_ID, "r1"))
    listen_ready.observe(ready("claude", CLEARED_ID, "r1", source="clear"))
    assert store.get(conn, "r1").endpoint == dead
    assert store.events(conn, "r1") == before


def test_the_launch_parent_is_compared_by_pid_and_start_time(conn):
    row = launch_claude(conn)
    assert not store.is_launch_parent(row, SEAT)                 # no pid recorded
    seated(conn)
    row = store.get(conn, "r1")
    assert store.is_launch_parent(row, SEAT)
    assert store.is_launch_parent(row, proc.ProcId(SEAT.pid, SEAT.started + 0.5))
    assert not store.is_launch_parent(row, proc.ProcId(SEAT.pid, SEAT.started + 30))
    assert not store.is_launch_parent(row, proc.identity(os.getppid()))
    assert not store.is_launch_parent(row, None)


def test_an_id_recorded_for_another_launch_does_not_reclaim(conn, endpoint, dead):
    launch_claude(conn, "r0", session_id="other-minted-id")
    store.learn_session(conn, "r0", CLEARED_ID, "clear")
    launch_claude(conn)
    endpoint(dead)
    listen_ready.observe(ready("claude", CLAUDE_ID, "r1"))
    before = store.events(conn, "r1")
    endpoint(NESTED)
    listen_ready.observe(ready("claude", CLEARED_ID, "r1", source="startup"))
    assert store.get(conn, "r1").endpoint == dead
    assert store.events(conn, "r1") == before


def test_a_codex_launch_is_reclaimed_only_by_its_thread_id(conn, endpoint, dead):
    launch_codex(conn)
    store.set_facts(conn, "c1", pid=SEAT.pid, pid_started=SEAT.started)
    endpoint(dead)
    listen_ready.observe(ready("codex", THREAD_ID, "c1"))
    # Neither a parent nor an id it doesn't know moves a Codex claim.
    endpoint(NESTED, parent=SEAT)
    listen_ready.observe(ready("codex", "thr-other", "c1"))
    assert store.get(conn, "c1").endpoint == dead
    endpoint(NESTED)
    listen_ready.observe(ready("codex", THREAD_ID, "c1", source="resume"))
    assert store.get(conn, "c1").endpoint == NESTED
    [started, moved] = store.events(conn, "c1")
    assert (started.kind, moved.kind) == (store.SESSION_TOOK_OVER, store.RECLAIMED)
    assert moved.detail == {"endpoint": NESTED, "was": dead}


def test_a_codex_launch_is_reclaimed_by_an_id_learned_after_a_clear(conn, endpoint, dead):
    launch_codex(conn)
    endpoint(dead)
    listen_ready.observe(ready("codex", THREAD_ID, "c1"))
    listen_ready.observe(ready("codex", "thr-cleared", "c1", source="clear"))
    endpoint(NESTED)
    listen_ready.observe(ready("codex", "thr-cleared", "c1", source="resume"))
    assert store.get(conn, "c1").endpoint == NESTED


LOADED_ID = "77777777-2222-4333-8444-555566667777"
COMPACTED_ID = "c0c0c0c0-3333-4444-8555-666677778888"


def held_by(conn, name, request_id="r1", session_id=CLAUDE_ID):
    launch_claude(conn, request_id, session_id=session_id)
    seated(conn, request_id)
    assert store.claim(conn, request_id, harness="claude", session_id=session_id,
                       endpoint=name) is not None


def test_a_load_while_the_old_endpoint_ends_moves_the_claim_within_the_wait(
        conn, endpoint, sibling):
    held_by(conn, sibling.name)
    endpoint(NEW, parent=SEAT)
    began = time.monotonic()
    listen_ready.observe(load("claude", LOADED_ID, "r1"))
    assert time.monotonic() - began < 1                  # returns to turns at once
    assert store.get(conn, "r1").endpoint == sibling.name
    threading.Timer(0.3, sibling.end).start()
    drained()
    assert time.monotonic() - began < listen_ready.OVERLAP_WAIT_S
    row = store.get(conn, "r1")
    assert (row.endpoint, row.state) == (NEW, "spawning")
    [moved] = store.events(conn, "r1")
    assert moved.detail == {"endpoint": NEW, "was": sibling.name, "by": "parent"}
    # An id first learned at load (the session was cleared in the gap) says so.
    assert store.session_ids(conn, "r1") == [(CLAUDE_ID, "minted"), (LOADED_ID, "load")]


def test_an_old_endpoint_alive_past_the_wait_keeps_the_claim_until_the_next_ready(
        conn, endpoint, sibling, monkeypatch):
    monkeypatch.setattr(listen_ready, "OVERLAP_WAIT_S", 0.5)
    held_by(conn, sibling.name)
    endpoint(NEW, parent=SEAT)
    listen_ready.observe(load("claude", LOADED_ID, "r1"))
    drained()
    assert store.get(conn, "r1").endpoint == sibling.name
    assert store.session_ids(conn, "r1") == [(CLAUDE_ID, "minted")]
    assert listen_ready._queue == []
    sibling.end()
    listen_ready.observe(ready("claude", CLEARED_ID, "r1", source="clear"))
    row = store.get(conn, "r1")
    assert (row.endpoint, row.state) == (NEW, "ready")
    assert store.session_ids(conn, "r1") == [(CLAUDE_ID, "minted"), (CLEARED_ID, "clear")]


def test_a_clear_inside_the_overlap_is_learned_in_arrival_order(
        conn, endpoint, sibling, monkeypatch):
    # The wait doesn't look again until the test lets it, and its clock stands still until
    # then, so the old endpoint ends and a third event arrives while the first two are
    # still queued, however slow the machine.
    waiting, look_again = threading.Event(), threading.Event()

    def step(_step_s):
        waiting.set()
        look_again.wait(PROC_WAIT_S)

    def clock():
        return float("inf") if look_again.is_set() else 0.0
    monkeypatch.setattr(listen_ready, "time",
                        SimpleNamespace(monotonic=clock, sleep=step))
    try:
        held_by(conn, sibling.name)
        endpoint(NEW, parent=SEAT)
        listen_ready.observe(load("claude", CLAUDE_ID, "r1"))
        listen_ready.observe(ready("claude", CLEARED_ID, "r1", source="clear"))
        assert store.session_ids(conn, "r1") == [(CLAUDE_ID, "minted")]
        assert waiting.wait(PROC_WAIT_S), "the wait never looked at the old endpoint"
        sibling.end()
        assert store.endpoint_gone(sibling.name)
        listen_ready.observe(ready("claude", COMPACTED_ID, "r1", source="compact"))
        assert len(listen_ready._queue) == 3
    finally:
        look_again.set()
    drained()
    row = store.get(conn, "r1")
    assert (row.endpoint, row.state) == (NEW, "ready")
    assert store.session_ids(conn, "r1") == [
        (CLAUDE_ID, "minted"), (CLEARED_ID, "clear"), (COMPACTED_ID, "compact")]
    found = store.resolve(conn, CLEARED_ID)
    assert found.request_id == "r1" and found.newest_session_id == COMPACTED_ID
    assert [e.kind for e in store.events(conn, "r1")] == [
        store.RECLAIMED, store.SESSION_TOOK_OVER, store.SESSION_TOOK_OVER]
    assert takeovers(conn) == [
        (CLEARED_ID, {"left": None, "start": True}),
        (COMPACTED_ID, {"left": CLEARED_ID, "start": False}),
    ]


def test_a_queued_clear_alone_is_the_newest_id(conn, endpoint, sibling):
    held_by(conn, sibling.name)
    endpoint(NEW, parent=SEAT)
    listen_ready.observe(load("claude", CLAUDE_ID, "r1"))
    listen_ready.observe(ready("claude", CLEARED_ID, "r1", source="clear"))
    sibling.end()
    drained()
    found = store.resolve(conn, CLEARED_ID)
    assert found.request_id == "r1" and found.newest_session_id == CLEARED_ID
    assert store.get(conn, "r1").state == "ready"


@pytest.mark.parametrize("overlapping", [False, True])
def test_a_load_and_a_ready_of_one_endpoint_arriving_at_once(
        conn, endpoint, dead, overlapping):
    # turns calls each listener on its own thread, so the two may run at the same time.
    for n in range(8):
        request_id, minted, cleared = f"r{n}", f"minted-{n}", f"cleared-{n}"
        if overlapping:
            child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
            ident = proc.identity(child.pid)
            held_by(conn, f"{ident.pid}@{ident.started:.6f}", request_id, minted)
        else:
            held_by(conn, dead, request_id, minted)
        endpoint(NEW, parent=SEAT)
        barrier = threading.Barrier(2)

        def arrive(event, barrier=barrier):
            barrier.wait()
            listen_ready.observe(event)

        threads = [threading.Thread(target=arrive, args=(e,)) for e in (
            load("claude", minted, request_id),
            ready("claude", cleared, request_id, source="clear"))]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        if overlapping:
            child.kill()
            child.wait()
            drained()
            listen_ready._drainer = None
        row = store.get(conn, request_id)
        assert (row.endpoint, row.state) == (NEW, "ready")
        assert [e.kind for e in store.events(conn, request_id)] == [
            store.RECLAIMED, store.SESSION_TOOK_OVER]
        assert store.session_ids(conn, request_id) == [(minted, "minted"), (cleared, "clear")]


@pytest.mark.parametrize("load_first", [True, False])
def test_a_ready_after_its_own_endpoints_load_of_the_same_id_names_its_source(
        conn, endpoint, dead, load_first):
    # The two arrive in either order; the `ready`'s source says how the id began.
    held_by(conn, dead)
    endpoint(NEW, parent=SEAT)
    events = [load("claude", LOADED_ID, "r1"),
              ready("claude", LOADED_ID, "r1", source="clear")]
    for event in events if load_first else events[::-1]:
        listen_ready.observe(event)
    assert store.session_ids(conn, "r1") == [(CLAUDE_ID, "minted"), (LOADED_ID, "clear")]
    found = store.resolve(conn, CLAUDE_ID)
    assert found.request_id == "r1" and found.newest_session_id == LOADED_ID


def test_a_ready_of_an_id_another_endpoint_loaded_leaves_its_source(conn, endpoint, dead):
    held_by(conn, dead)
    endpoint(NEW, parent=SEAT)
    listen_ready.observe(load("claude", LOADED_ID, "r1"))
    endpoint("3001@3.000000", parent=SEAT)
    listen_ready.observe(ready("claude", LOADED_ID, "r1", source="resume"))
    assert store.get(conn, "r1").endpoint == "3001@3.000000"
    assert store.session_ids(conn, "r1") == [(CLAUDE_ID, "minted"), (LOADED_ID, "load")]


def test_a_live_held_endpoint_that_is_not_a_sibling_waits_for_nothing(conn, endpoint):
    # The held endpoint runs, but its parent is not the launch's claude.
    held_by(conn, LIVE)
    endpoint(NEW, parent=SEAT)
    listen_ready.observe(load("claude", CLAUDE_ID, "r1"))
    listen_ready.observe(ready("claude", CLEARED_ID, "r1", source="clear"))
    assert listen_ready._drainer is None and listen_ready._queue == []
    assert store.get(conn, "r1").endpoint == LIVE
    assert store.session_ids(conn, "r1") == [(CLAUDE_ID, "minted")]


def test_a_nested_endpoint_beside_a_live_sibling_neither_queues_nor_waits(
        conn, endpoint, sibling):
    held_by(conn, sibling.name)
    endpoint(NESTED, parent=proc.identity(os.getppid()))
    listen_ready.observe(load("claude", CLAUDE_ID, "r1"))
    listen_ready.observe(ready("claude", NESTED_ID, "r1", source="clear"))
    assert listen_ready._drainer is None and listen_ready._queue == []
    sibling.end()
    assert store.get(conn, "r1").endpoint == sibling.name
    assert store.session_ids(conn, "r1") == [(CLAUDE_ID, "minted")]


def test_a_start_never_queues(conn, endpoint, sibling):
    held_by(conn, sibling.name)
    endpoint(NEW, parent=SEAT)
    assert listen_handoff.answer(start("claude", CLAUDE_ID, "r1")) is None
    assert listen_ready._drainer is None and listen_ready._queue == []


def test_the_held_endpoint_is_gone_only_when_its_process_has_ended(dead):
    assert store.endpoint_gone(dead)
    assert not store.endpoint_gone(LIVE)
    assert not store.endpoint_gone(str(os.getpid()))        # a pid alone, alive
    assert store.endpoint_gone(dead.partition("@")[0]) == (
        proc.identity(int(dead.partition("@")[0])) is None)
    assert not store.endpoint_gone("not-an-endpoint")


def test_a_codex_host_ready_claims_and_learns_the_thread_id(conn, endpoint):
    launch_codex(conn)
    listen_ready.observe(ready("codex", THREAD_ID, "c1"))
    row = store.get(conn, "c1")
    assert (row.endpoint, row.state, row.session_id) == (PARENT, "ready", THREAD_ID)
    assert store.session_ids(conn, "c1") == [(THREAD_ID, "startup")]
    assert store.resolve(conn, THREAD_ID).request_id == "c1"


def test_a_codex_launch_the_sender_learned_claims_only_by_that_id(conn, endpoint):
    launch_codex(conn)
    store.learn_session(conn, "c1", THREAD_ID, "sender")
    endpoint(NESTED)
    listen_ready.observe(ready("codex", "thr-other", "c1"))
    assert store.get(conn, "c1").endpoint is None
    endpoint(PARENT)
    listen_ready.observe(ready("codex", THREAD_ID, "c1"))
    assert store.get(conn, "c1").endpoint == PARENT


def test_a_nested_codex_host_gets_nothing(conn, endpoint):
    launch_codex(conn)
    listen_ready.observe(ready("codex", THREAD_ID, "c1"))
    endpoint(NESTED)
    listen_ready.observe(ready("codex", "thr-nested", "c1"))
    assert store.session_ids(conn, "c1") == [(THREAD_ID, "startup")]
    assert listen_codex.answer(start("codex", "thr-nested", "c1")) is None


@pytest.mark.parametrize("mode", ["interactive", "exec", None])
def test_a_codex_launch_not_composed_for_the_host_is_never_claimed(conn, endpoint, mode):
    launch_codex(conn, mode=mode)
    listen_ready.observe(ready("codex", THREAD_ID, "c1"))
    assert listen_codex.answer(start("codex", THREAD_ID, "c1")) is None
    row = store.get(conn, "c1")
    assert (row.endpoint, row.state, row.session_id) == (None, "spawning", None)


def test_a_session_of_another_harness_does_not_claim(conn, endpoint):
    launch_codex(conn)
    listen_ready.observe(ready("claude", CLAUDE_ID, "c1"))
    assert store.get(conn, "c1").endpoint is None


def test_gone_adds_an_event_for_the_held_launch(conn, endpoint):
    launch_claude(conn)
    listen_ready.observe(ready("claude", CLAUDE_ID, "r1"))
    listen_ready.observe(Event("gone", "claude", CLAUDE_ID, stamp("r1"), reason="exited"))
    [event] = [event for event in store.events(conn, "r1") if event.kind == "gone"]
    assert (event.kind, event.session_id, event.detail) == ("gone", CLAUDE_ID,
                                                            {"reason": "exited"})


def test_ready_never_moves_a_row_back(conn, endpoint):
    launch_claude(conn)
    store.set_state(conn, "r1", "sending")
    store.set_state(conn, "r1", "first-sent")
    listen_ready.observe(ready("claude", CLAUDE_ID, "r1"))
    assert store.get(conn, "r1").state == "first-sent"
    assert takeovers(conn) == [(CLAUDE_ID, {"left": None, "start": False})]


def test_the_first_recorded_ready_of_a_launch_already_ready_is_a_baseline(conn, endpoint):
    launch_claude(conn)
    assert store.set_state(conn, "r1", "ready")
    listen_ready.observe(load("claude", CLAUDE_ID, "r1"))
    listen_ready.observe(ready("claude", CLEARED_ID, "r1", source="clear"))
    assert takeovers(conn) == [(CLEARED_ID, {"left": None, "start": False})]


def test_without_a_stamp_or_a_store_nothing_is_written(endpoint):
    path = store.path()
    assert listen_ready.observe(ready("claude", CLAUDE_ID, "r1")) is None
    assert listen_ready.observe(Event("ready", "claude", CLAUDE_ID, {})) is None
    assert listen_handoff.answer(start("claude", CLAUDE_ID, "r1")) is None
    assert listen_codex.answer(start("codex", THREAD_ID, "c1")) is None
    assert not path.exists()


def test_an_unknown_request_claims_nothing(conn, endpoint):
    launch_claude(conn)
    listen_ready.observe(ready("claude", CLAUDE_ID, "r-unknown"))
    assert store.get(conn, "r1").endpoint is None


def test_of_two_endpoints_claiming_at_once_exactly_one_wins(conn):
    launch_codex(conn)
    barrier = threading.Barrier(2)
    won = []

    def race(name):
        conn = store.connect()
        try:
            barrier.wait()
            if store.claim(conn, "c1", harness="codex", session_id=None,
                           endpoint=name) is not None:
                won.append(name)
        finally:
            conn.close()

    threads = [threading.Thread(target=race, args=(n,)) for n in (PARENT, NESTED)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(won) == 1 and store.get(conn, "c1").endpoint == won[0]


def test_of_two_endpoints_reclaiming_at_once_exactly_one_wins(conn, dead):
    launch_claude(conn)
    seated(conn)
    assert store.claim(conn, "r1", harness="claude", session_id=CLAUDE_ID,
                       endpoint=dead) is not None
    barrier = threading.Barrier(2)
    won = []

    def race(name):
        conn = store.connect()
        try:
            barrier.wait()
            if store.claim(conn, "r1", harness="claude", session_id=CLAUDE_ID,
                           endpoint=name, parent=SEAT) is not None:
                won.append(name)
        finally:
            conn.close()

    # Both alive, as a reclaiming endpoint is, so the loser can't take it from the winner.
    parent = proc.identity(os.getppid())
    other = f"{parent.pid}@{parent.started:.6f}"
    threads = [threading.Thread(target=race, args=(n,)) for n in (LIVE, other)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(won) == 1 and store.get(conn, "r1").endpoint == won[0]
    assert [e.kind for e in store.events(conn, "r1")] == [store.RECLAIMED]


# -- the Codex seat listener ---------------------------------------------------------------


def test_a_codex_seat_gets_its_identity_block_and_instructions(conn, endpoint):
    launch_codex(conn, values={"instructions": "Build what the brief says."},
                 project_key="moxi", identity="builder", scope="moxi", posture="go")
    text = listen_codex.answer(start("codex", THREAD_ID, "c1"))
    handoff_dir = handoffs.own_handoffs_dir()
    assert text == "\n".join([
        "--- LAUNCH IDENTITY (stamped at launch) ---",
        "project cwd:   /work",
        "project key:   moxi",
        "identity:      builder@moxi",
        f"handoff dir:   {handoff_dir}",
        "",
        "--- THIS LAUNCH (new at each launch) ---",
        f"session id:    {THREAD_ID}",
        "start posture: go",
    ]) + "\n\nBuild what the brief says."
    # turns cuts a long answer from its end: the session id comes before the instructions.


@pytest.mark.parametrize("source", ["startup", "resume", "clear", "compact"])
def test_the_instructions_file_is_read_at_every_start(conn, endpoint, tmp_path, source):
    brief = tmp_path / "builder.md"
    brief.write_text("first text\n", encoding="utf-8")
    launch_codex(conn, values={"instructions_file": str(brief)})
    assert listen_codex.answer(start("codex", THREAD_ID, "c1")).endswith("first text")
    brief.write_text("second text\n", encoding="utf-8")
    assert listen_codex.answer(start("codex", THREAD_ID, "c1", source=source)).endswith(
        "second text")


def test_an_unreadable_instructions_file_still_gives_the_block(conn, endpoint, tmp_path):
    launch_codex(conn, values={"instructions_file": str(tmp_path / "missing.md")})
    text = listen_codex.answer(start("codex", THREAD_ID, "c1"))
    assert text.startswith(common.HEADER) and text.endswith("start posture: go")


def test_a_codex_launch_without_a_key_names_no_handoff_dir(conn, endpoint):
    launch_codex(conn, preset_kind=None, preset_name=None)
    assert "handoff dir:" not in listen_codex.answer(start("codex", THREAD_ID, "c1"))


def test_a_claude_session_gets_no_codex_instructions(conn, endpoint):
    launch_claude(conn, values={"mode": "interactive", "instructions": "x"})
    assert listen_codex.answer(start("claude", CLAUDE_ID, "r1")) is None



ACP_ID = "acp-session-0001"


def launch_acp(conn, harness="claude", request_id="a1", values=None, **overrides):
    args = {"request_id": request_id, "by": "someone", "harness": harness,
            "target": "acp", "cwd": "/work", "values": {"mode": "acp", **(values or {})},
            "argv": ["moxi-turns-acp-host", "--harness", harness], "env": stamp(request_id),
            "posture": "go", "preset_kind": "seat", "preset_name": "builder"}
    args.update(overrides)
    return store.insert(conn, **args).row


@pytest.mark.parametrize("harness", ["claude", "codex"])
def test_an_acp_startup_ready_learns_its_id_with_source_acp(conn, endpoint, harness):
    launch_acp(conn, harness)
    listen_ready.observe(ready(harness, ACP_ID, "a1"))
    row = store.get(conn, "a1")
    assert (row.endpoint, row.state, row.session_id) == (PARENT, "ready", ACP_ID)
    assert store.session_ids(conn, "a1") == [(ACP_ID, "acp")]


def test_an_acp_clear_keeps_its_own_source(conn, endpoint):
    launch_acp(conn)
    listen_ready.observe(ready("claude", ACP_ID, "a1"))
    listen_ready.observe(ready("claude", CLEARED_ID, "a1", source="clear"))
    assert store.session_ids(conn, "a1") == [(ACP_ID, "acp"), (CLEARED_ID, "clear")]


def test_an_acp_startup_ready_without_an_id_only_moves_the_state(conn, endpoint):
    launch_acp(conn)
    listen_ready.observe(ready("claude", None, "a1"))
    row = store.get(conn, "a1")
    assert (row.endpoint, row.state, row.session_id) == (PARENT, "ready", None)
    assert store.session_ids(conn, "a1") == []
    assert takeovers(conn, "a1") == []
    store.learn_session(conn, "a1", ACP_ID, "acp")
    row = store.get(conn, "a1")
    assert previous.replaced(conn, row, ACP_ID).reason == "order-unknown"


def test_an_acp_first_turn_can_find_an_id_before_the_idless_ready_is_recorded(
        conn, endpoint):
    launch_acp(conn, "claude", brief="Read the brief.")
    seated(conn, "a1")
    delivery = SimpleNamespace(wait_started=lambda timeout: SimpleNamespace(KIND="started"))
    session = SimpleNamespace(session_id=ACP_ID, deliver=lambda *a, **k: delivery)
    turns = SimpleNamespace(wait_ready=lambda **kwargs: session)
    assert first.send(conn, "a1", turns=turns, ready_wait_s=0, first_wait_s=0).outcome == "sent"
    listen_ready.observe(ready("claude", None, "a1"))
    assert takeovers(conn, "a1") == []
    row = store.get(conn, "a1")
    assert (row.session_id, row.state) == (ACP_ID, "first-sent")
    assert previous.replaced(conn, row, ACP_ID).reason == "order-unknown"


@pytest.mark.parametrize("harness", ["claude", "codex"])
def test_an_acp_seat_gets_only_its_session_id_at_start(conn, endpoint, harness):
    launch_acp(conn, harness, values={"instructions": "Build what the brief says."},
               project_key="moxi")
    text = listen_codex.answer(start(harness, ACP_ID, "a1"))
    # The identity block, the instructions and the posture are in the host's
    # instructions file already.
    assert text == "\n".join(["--- THIS LAUNCH (new at each launch) ---",
                              f"session id:    {ACP_ID}"])


def test_an_acp_seat_before_its_id_gets_no_start_text(conn, endpoint):
    launch_acp(conn)
    assert listen_codex.answer(start("claude", None, "a1")) is None
    assert store.get(conn, "a1").endpoint == PARENT


def test_a_nested_session_under_an_acp_launch_gets_no_start_text(conn, endpoint):
    launch_acp(conn)
    listen_ready.observe(ready("claude", ACP_ID, "a1"))
    endpoint(NESTED)
    assert listen_codex.answer(start("claude", NESTED_ID, "a1")) is None

def test_an_acp_ready_records_one_redacted_initialize_event(conn, endpoint):
    launch_acp(conn)
    raw = {"protocolVersion": 1,
           "agentInfo": {"name": "agent", "title": "Agent", "version": "2.0",
                         "token": "secret-token"},
           "capabilities": ["loadSession", "sessionCapabilities"],
           "authMethods": ["oauth"], "signIn": None, "extra": "secret-extra"}
    event = ready("claude", ACP_ID, "a1")
    event.acp_initialize = raw
    listen_acp.observe(event)
    listen_acp.observe(event)
    found = [seen for seen in store.events(conn, "a1") if seen.kind == listen_acp.INITIALIZE]
    assert len(found) == 1
    assert found[0].detail == {"protocolVersion": 1,
                                "agentInfo": {"name": "agent", "title": "Agent",
                                              "version": "2.0"},
                                "capabilities": ["loadSession", "sessionCapabilities"],
                                "authMethods": ["oauth"], "signIn": None, "posture": "go"}
    assert "secret" not in str(found[0].detail)


def test_an_acp_answered_interaction_records_a_redacted_event(conn, endpoint):
    launch_acp(conn)
    record = {"interaction": "i1", "kind": "permission", "title": "Run a command",
              "detail": {"rawInput": {"command": "rm -rf /secret"}},
              "options": [{"option": "once", "name": "Allow once", "kind": "allow_once"}],
              "chosen_kind": "allow_once", "closed_at": 1.0, "how": "answered",
              "by": "socket"}
    event = Event("interaction", "claude", ACP_ID, stamp("a1"), interaction=record)
    listen_acp.observe(event)
    found = [seen for seen in store.events(conn, "a1") if seen.kind == listen_acp.INTERACTION]
    assert len(found) == 1
    assert found[0].detail == {"kind": "permission", "optionKind": "allow_once",
                                "by": "socket", "how": "answered"}
    assert "secret" not in str(found[0].detail) and "Run a command" not in str(found[0].detail)


def test_an_open_interaction_and_a_non_acp_launch_record_nothing(conn, endpoint):
    launch_acp(conn)
    opened = Event("interaction", "claude", ACP_ID, stamp("a1"),
                   interaction={"kind": "permission", "closed_at": None})
    listen_acp.observe(opened)
    assert store.events(conn, "a1") == []


def test_the_initialize_detail_is_trimmed_to_the_cap():
    raw = {"protocolVersion": 1, "agentInfo": {"name": "a"},
           "capabilities": [f"capability-{index:04d}" for index in range(1000)],
           "authMethods": [], "signIn": None}
    detail = listen_acp.initialize_detail(raw, posture="go")
    import json as _json
    assert len(_json.dumps(detail).encode()) <= store.DETAIL_CAP
    assert detail["capabilities"] == sorted(detail["capabilities"])

# -- the handoff pointer -------------------------------------------------------------------


def pointer(path, date):
    return (f"Handoff waiting: {path} ({date}). Read it before other work, then run: "
            f"{handoffs.take_command(path)}")


def handoff(key, date="2026-10-29", count=1, handoff_dir=None):
    path = (handoff_dir or handoffs.own_handoffs_dir()) / handoffs.file_name(key, date, count)
    path.write_text("where the work is\n", encoding="utf-8")
    return path


def test_a_seat_is_pointed_to_its_newest_waiting_handoff_at_every_start_until_taken(
        conn, endpoint):
    launch_claude(conn)
    handoff("lead", "2026-10-28")
    newest = handoff("lead", "2026-10-29", 2)
    assert listen_handoff.answer(start("claude", CLAUDE_ID, "r1")) == pointer(
        newest, "2026-10-29")
    assert store.picked(conn, "lead") == []
    launch_claude(conn, "r2", session_id=CLEARED_ID)
    assert listen_handoff.answer(start("claude", CLEARED_ID, "r2")) == pointer(
        newest, "2026-10-29")
    taken = handoffs.take(env={listeners.REQUEST_ENV: "r2"})
    assert (taken.key, taken.path, taken.request_id) == ("lead", newest, "r2")
    assert store.picked(conn, "lead") == [str(newest)]
    launch_claude(conn, "r3", session_id=NESTED_ID)
    assert listen_handoff.answer(start("claude", NESTED_ID, "r3")) is None


def test_a_shown_pick_an_older_launcher_wrote_still_counts(conn, endpoint):
    launch_claude(conn)
    shown = handoff("lead")
    store.add_pick(conn, str(shown), "lead", "shown", request_id="r0")
    assert listen_handoff.answer(start("claude", CLAUDE_ID, "r1")) is None
    newer = handoff("lead", "2026-10-30")
    assert listen_handoff.answer(start("claude", CLAUDE_ID, "r1")) == pointer(
        newer, "2026-10-30")


def test_with_notes_and_no_notes_dir_a_seat_is_pointed_to_nothing(conn, endpoint, monkeypatch):
    # A handoff is read only from the launch's notes directory; a handoff in the
    # launcher's own folder is not offered while notes is installed.
    launch_claude(conn)
    handoff("lead")
    homeless = SimpleNamespace(state=modules.PRESENT, ok=True, reason="", api=SimpleNamespace(
        handoffs_dir=lambda path, *, create=False, override=None: None))
    real_load = modules.load
    monkeypatch.setattr(modules, "available", lambda name: name == "notes")
    monkeypatch.setattr(modules, "load", lambda name, interface=None:
                        homeless if name == "notes" else real_load(name, interface=interface))
    assert listen_handoff.answer(start("claude", CLAUDE_ID, "r1")) is None
    assert store.picked(conn, "lead") == []


def test_the_lines_answer_at_a_clear_and_not_at_a_compaction(conn, endpoint):
    launch_claude(conn)
    waiting = handoff("lead")
    handoff("planner", "2026-10-28")
    assert listen_handoff.answer(start("claude", CLAUDE_ID, "r1")) == pointer(
        waiting, "2026-10-29")
    listen_ready.observe(ready("claude", CLAUDE_ID, "r1"))
    cleared = listen_handoff.answer(start("claude", CLEARED_ID, "r1", source="clear"))
    assert cleared == pointer(waiting, "2026-10-29")
    assert listen_handoff.answer(start("claude", CLEARED_ID, "r1", source="compact")) is None
    assert store.picked(conn, "lead") == []


def test_a_clear_in_a_session_that_did_not_claim_the_launch_gets_nothing(conn, endpoint):
    launch_claude(conn)
    listen_ready.observe(ready("claude", CLAUDE_ID, "r1"))
    handoff("lead")
    endpoint(NESTED)
    assert listen_handoff.answer(start("claude", NESTED_ID, "r1", source="clear")) is None


def test_a_resume_of_a_held_launch_is_pointed_and_marks_nothing(conn, endpoint):
    launch_claude(conn)
    waiting = handoff("lead")
    handoff("planner", "2026-10-28")
    text = listen_handoff.answer(start("claude", CLAUDE_ID, "r1", source="resume"))
    assert text == pointer(waiting, "2026-10-29")
    assert store.picked(conn, "lead") == [] and store.picked(conn, "planner") == []
    assert listen_handoff.answer(start("claude", CLAUDE_ID, "r1", source="resume")) == text


def test_each_seat_gets_its_own_pointer_and_start_leaves_the_files_alone(conn, endpoint):
    launch_claude(conn)
    own = handoff("lead", "2026-10-20")
    other = handoff("planner")
    before = {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in (own, other)}
    assert listen_handoff.answer(start("claude", CLAUDE_ID, "r1")) == pointer(
        own, "2026-10-20")
    event = Event("start", "claude", "hand-1", {"MOXI_COMMS_NAME": "planner"},
                  source="startup")
    assert listen_handoff.answer(event) == pointer(other, "2026-10-29")
    assert {path: (path.read_bytes(), path.stat().st_mtime_ns)
            for path in own.parent.iterdir()} == before
    assert store.picked(conn, "lead") == [] and store.picked(conn, "planner") == []


def test_a_seat_with_only_other_seats_handoffs_gets_no_pointer(conn, endpoint):
    launch_claude(conn)
    handoff("planner")
    assert listen_handoff.answer(start("claude", CLAUDE_ID, "r1")) is None
    event = Event("start", "claude", "hand-1", {"MOXI_COMMS_NAME": "lead"},
                  source="startup")
    assert listen_handoff.answer(event) is None
    assert store.picked(conn, "lead") == [] and store.picked(conn, "planner") == []


def test_a_relaunch_gets_its_waiting_handoff_after_a_clear_and_a_resume(conn, endpoint):
    carried = handoff("lead", "2026-10-28")
    launch_claude(conn, handoff_path=str(carried), handoff_key="lead")
    waiting = handoff("lead")
    relaunch = {"MOXI_LAUNCHER_RELAUNCH": "1"}

    assert listen_handoff.answer(start("claude", CLAUDE_ID, "r1", **relaunch)) is None
    listen_ready.observe(ready("claude", CLAUDE_ID, "r1", **relaunch))

    cleared = start("claude", CLEARED_ID, "r1", source="clear", **relaunch)
    assert listen_handoff.answer(cleared) == pointer(waiting, "2026-10-29")
    listen_ready.observe(ready("claude", CLEARED_ID, "r1", source="clear", **relaunch))

    resumed = start("claude", CLEARED_ID, "r1", source="resume", **relaunch)
    assert listen_handoff.answer(resumed) == pointer(waiting, "2026-10-29")
    assert store.picked(conn, "lead") == [str(carried)]


def test_a_headless_launch_gets_no_pointer(conn, endpoint):
    launch_claude(conn, target="headless")
    handoff("lead")
    handoff("planner")
    assert listen_handoff.answer(start("claude", CLAUDE_ID, "r1")) is None
    assert store.picked(conn, "lead") == []


def test_a_nested_session_gets_no_pointer_and_marks_nothing(conn, endpoint):
    launch_claude(conn)
    listen_ready.observe(ready("claude", CLAUDE_ID, "r1"))
    handoff("lead")
    handoff("planner")
    endpoint(NESTED)
    assert listen_handoff.answer(start("claude", NESTED_ID, "r1")) is None
    assert store.picked(conn, "lead") == []
    endpoint(PARENT)
    assert listen_handoff.answer(start("claude", CLAUDE_ID, "r1")) is not None


def test_the_handoff_given_to_a_launch_is_not_offered_again(conn, endpoint):
    given = handoff("lead")
    launch_claude(conn, handoff_path=str(given), handoff_key="lead")
    assert listen_handoff.answer(start("claude", CLAUDE_ID, "r1")) is None


def test_a_handoff_given_to_a_failed_launch_still_waits(conn, endpoint):
    given = handoff("lead")
    launch_claude(conn, "r0", session_id=NESTED_ID, handoff_path=str(given),
                  handoff_key="lead")
    store.set_state(conn, "r0", "failed", reason="no-ready")
    launch_claude(conn)
    assert str(given) in listen_handoff.answer(start("claude", CLAUDE_ID, "r1"))


def test_a_session_started_by_hand_is_shown_its_handoff_and_never_marks_it(conn,
                                                                           endpoint):
    waiting = handoff("planner")
    event = Event("start", "claude", "hand-1", {"MOXI_COMMS_NAME": "planner"},
                  source="startup")
    for _ in range(2):
        assert listen_handoff.answer(event) == (
            pointer(waiting, "2026-10-29"))
    assert store.picked(conn, "planner") == []


def test_a_session_started_by_hand_gets_its_own_pointer_at_a_resume(conn, endpoint):
    waiting = handoff("planner")
    handoff("lead", "2026-10-28")
    event = Event("start", "claude", "hand-1", {"MOXI_COMMS_NAME": "planner"},
                  source="resume")
    assert listen_handoff.answer(event) == pointer(waiting, "2026-10-29")
    assert store.picked(conn, "planner") == [] and store.picked(conn, "lead") == []


def test_a_session_by_hand_reads_no_store_it_would_have_to_make(endpoint):
    waiting = handoff("planner")
    event = Event("start", "codex", "thr", {"MOXI_COMMS_NAME": "planner"},
                  source="startup")
    assert str(waiting) in listen_handoff.answer(event)
    assert not store.path().exists()


def test_a_session_without_a_key_gets_no_pointer_in_a_shared_handoff_dir(conn, endpoint):
    launch_claude(conn, preset_kind=None, preset_name=None)
    handoff("lead")
    handoff("planner", "2026-10-28")
    assert listen_handoff.answer(start("claude", CLAUDE_ID, "r1")) is None
    assert listen_handoff.answer(Event("start", "claude", "x", {"PWD": "/work"},
                                       source="resume")) is None
    assert store.picked(conn, "lead") == [] and store.picked(conn, "planner") == []


def test_a_session_without_a_key_in_an_empty_handoff_dir_gets_nothing(conn, endpoint):
    launch_claude(conn, preset_kind=None, preset_name=None)
    assert listen_handoff.answer(start("claude", CLAUDE_ID, "r1")) is None


def test_the_key_of_a_project_launch_is_its_project_key(conn, endpoint):
    launch_claude(conn, preset_kind="project", preset_name="moxi-preset", project_key="moxi")
    waiting = handoff("moxi")
    assert str(waiting) in listen_handoff.answer(start("claude", CLAUDE_ID, "r1"))
    assert store.picked(conn, "moxi") == []


@pytest.fixture
def stand_in_notes(monkeypatch, tmp_path):
    """notes installed, as a stand-in whose `handoffs_dir` reads nothing and answers one
    folder. It wraps the fixtures' own `available` and `load`, so a projects read still
    fails the test."""
    calls = []
    handoff_dir = tmp_path / "notes" / "code" / "alpha" / "handoffs"

    def handoffs_dir(path, *, create=False, override=None):
        calls.append((path, create, override))
        if create:
            handoff_dir.mkdir(parents=True, exist_ok=True)
        return handoff_dir

    found = SimpleNamespace(state=modules.PRESENT, reason="",
                            api=SimpleNamespace(handoffs_dir=handoffs_dir))
    available, load = modules.available, modules.load
    monkeypatch.setattr(modules, "available", lambda name: name == "notes" or available(name))
    monkeypatch.setattr(modules, "load", lambda name, *, interface=None: (
        found if name == "notes" else load(name, interface=interface)))
    return SimpleNamespace(calls=calls, handoff_dir=handoff_dir)


def test_with_notes_a_launched_seat_is_pointed_into_notes_dir(conn, endpoint,
                                                                 stand_in_notes):
    launch_claude(conn, cwd="/work/alpha")
    stand_in_notes.handoff_dir.mkdir(parents=True)
    waiting = handoff("lead", handoff_dir=stand_in_notes.handoff_dir)
    handoff("lead", "2026-10-30")  # the launcher's own folder is not where it looks
    text = listen_handoff.answer(start("claude", CLAUDE_ID, "r1"))
    assert text == pointer(waiting, "2026-10-29")
    assert stand_in_notes.calls == [("/work/alpha", True, None)]
    assert store.picked(conn, "lead") == []


def test_with_notes_a_session_by_hand_is_pointed_into_notes_dir(conn, endpoint,
                                                                   stand_in_notes):
    stand_in_notes.handoff_dir.mkdir(parents=True)
    waiting = handoff("planner", handoff_dir=stand_in_notes.handoff_dir)
    event = Event("start", "claude", "hand-1",
                  {"MOXI_COMMS_NAME": "planner", "PWD": "/work/alpha"}, source="startup")
    assert str(waiting) in listen_handoff.answer(event)
    assert stand_in_notes.calls == [("/work/alpha", True, None)]
    assert store.picked(conn, "planner") == []


def test_a_codex_seat_gets_both_answers(conn, endpoint):
    launch_codex(conn, values={"instructions": "Build."})
    waiting = handoff("builder")
    assert listen_codex.answer(start("codex", THREAD_ID, "c1")).endswith("Build.")
    assert str(waiting) in listen_handoff.answer(start("codex", THREAD_ID, "c1"))


def test_the_own_dir_is_the_handoffs_store():
    assert handoffs.own_handoffs_dir() == Layout("launcher").data_dir() / "handoffs"


# -- the hold at a build job's Stop --------------------------------------------------------


#: The marks a marked queue run records.
RUN_MARKS = {"warn_at": "1x", "stop_at": "1.5x"}


def build_brief(tmp_path, role: str) -> str:
    """A rounds brief whose fixed line names `role`."""
    round_name = "proj/r"
    return (f"Brief for round {round_name}, stage B1, role {role}; lead planner; "
            f"round folder {tmp_path / 'round'}.\n\nDo the work.\n")


def queued(conn, tmp_path, *, role: str = "build", hand_in_root: bool = True,
           runs=None, request_id: str = "r1", job_id: str = "j", **settings):
    """A running agent job whose brief names `role`, with its own `hand_in_root` when
    asked, and `runs` (one marked run launched as `request_id` by default)."""
    if hand_in_root:
        settings["hand_in_root"] = str(tmp_path)
    job = queue_store.add(conn, job_id=job_id, by="someone", work="build",
                          harness="claude", chain=job_id, notify=None, cwd=str(tmp_path),
                          brief=build_brief(tmp_path, role), settings=settings)
    if runs is None:
        runs = [{"n": 1, "request_id": request_id, "entry": "a1", "marks": RUN_MARKS}]
    return queue_store.update(conn, job.seq, state="running", request_id=request_id,
                              runs=runs)


def run_env(job, n: int = 1, request_id: str = "r1", **more) -> dict[str, str]:
    """A marked queue run's session environment: this process's, with the launch's stamp,
    the notice mark, the queue's way out and run `n`'s own hand-off file."""
    return {**os.environ, "MOXI_LAUNCHER_REQUEST": request_id,
            "MOXI_USAGE_WARN_AT": "1x", "MOXI_USAGE_STOP_AT": "1.5x",
            "MOXI_USAGE_STOP_WAY_OUT": "queue",
            "MOXI_USAGE_STOP_HANDOFF": str(tick.handoff_path(job, {"n": n})), **more}


def launched_run(conn, job, *, n: int = 1, request_id: str = "r1",
                 session_id: str = CLAUDE_ID, target: str = "headless"):
    """The launch row of run `n` of `job` and its Stop event."""
    env = run_env(job, n, request_id)
    launch_claude(conn, request_id, env=env, target=target, session_id=session_id)
    return Event("stop", "claude", session_id, env)


def held_text(job, n: int = 1) -> str:
    return listen_handoff.HOLD_TEXT.format(path=tick.handoff_path(job, {"n": n}))


def write_handoff(job, text: str, n: int = 1, *, newline: str | None = None) -> None:
    path = tick.handoff_path(job, {"n": n})
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline=newline) as handoff_fh:
        handoff_fh.write(text)


class FakeUsage:
    """usage's API as the hold reads it: the stamps' names, and `fired_purposes` and
    `stop_state` answering what the test set, each call recorded."""

    STOP_HANDOFF_ENV = "MOXI_USAGE_STOP_HANDOFF"
    STOP_WAY_OUT_ENV = "MOXI_USAGE_STOP_WAY_OUT"
    QUEUE_STOP_WAY_OUT = "queue"

    def __init__(self):
        self.notice_at = None
        self.past_mark = True
        self.calls = []

    def fired_purposes(self, session_id, *, harness=None, env=None):
        self.calls.append(("fired_purposes", session_id))
        times = {"notice": self.notice_at, "queue-stop": None}
        return SimpleNamespace(purpose=lambda name: SimpleNamespace(fired_at=times[name]))

    def stop_state(self, session_id, *, harness, stamps=None, record_path=None, env=None,
                   session_roots=None):
        self.calls.append(("stop_state", session_id, record_path))
        return SimpleNamespace(past_mark=self.past_mark)


@pytest.fixture
def usage_stand_in(monkeypatch):
    """usage loaded as `FakeUsage`; `.loads` counts each load of usage."""
    fake = FakeUsage()
    fake.loads = 0
    real = modules.load

    def load(name, *, interface=None):
        if name == "usage":
            fake.loads += 1
            return SimpleNamespace(ok=True, api=fake, state="ok")
        return real(name, interface=interface)

    monkeypatch.setattr(modules, "load", load)
    return fake


@pytest.fixture
def real_usage(monkeypatch):
    """usage's own stop and mark readers, the stop's latch forgotten around the test, and
    usage's growth weight held still so the mark stays where a record's first requests put
    it."""
    stop = pytest.importorskip("moxi_usage.stop")
    thresholds = pytest.importorskip("moxi_usage.thresholds")
    monkeypatch.setattr(thresholds, "STARTING_WEIGHT_CALLS", 10 ** 15)
    stop.reset()
    yield stop
    stop.reset()


@pytest.mark.parametrize("role", ["build", "fix"])
def test_a_build_jobs_marked_run_past_its_mark_with_no_hand_off_is_held(
        role, conn, endpoint, usage_stand_in, tmp_path):
    job = queued(conn, tmp_path, role=role)
    event = launched_run(conn, job)
    assert listen_handoff.hold(event) == held_text(job)
    assert str(tick.handoff_path(job, {"n": 1})) in listen_handoff.hold(event)


@pytest.mark.parametrize("text", ["", "Done the work.\nstate: done\n", "state:\n",
                                  "state: finished\n", "status: done\n"])
def test_a_hand_off_whose_first_line_names_no_state_is_held(
        text, conn, endpoint, usage_stand_in, tmp_path):
    job = queued(conn, tmp_path)
    write_handoff(job, text)
    assert listen_handoff.hold(launched_run(conn, job)) == held_text(job)


@pytest.mark.parametrize("text,newline", [
    ("state: left\ndone: a\n", None), ("state: done\n", None),
    ("state: blocked: why\n", None), ("state: blocked\n", None),
    ("\ufeffstate: left\n", None), ("state: done\nleft: none\n", "\r\n"),
])
def test_a_hand_off_whose_first_line_names_a_state_is_not_held(
        text, newline, conn, endpoint, usage_stand_in, tmp_path):
    job = queued(conn, tmp_path)
    write_handoff(job, text, newline=newline)
    assert listen_handoff.hold(launched_run(conn, job)) is None
    assert usage_stand_in.calls == []


def test_a_notice_that_fired_is_the_mark_and_the_record_is_not_read(
        conn, endpoint, usage_stand_in, tmp_path):
    usage_stand_in.past_mark = False
    job = queued(conn, tmp_path)
    event = launched_run(conn, job)
    usage_stand_in.notice_at = time.time()
    assert listen_handoff.hold(event) == held_text(job)
    assert [call[0] for call in usage_stand_in.calls] == ["fired_purposes"]


def test_a_run_under_its_mark_is_not_held(conn, endpoint, usage_stand_in, tmp_path):
    usage_stand_in.past_mark = False
    job = queued(conn, tmp_path)
    assert listen_handoff.hold(launched_run(conn, job)) is None
    assert [call[0] for call in usage_stand_in.calls] == ["fired_purposes", "stop_state"]


def test_the_record_a_ready_kept_is_the_one_read(conn, endpoint, usage_stand_in, tmp_path):
    job = queued(conn, tmp_path)
    event = launched_run(conn, job)
    store.add_event(conn, listen_ready.RECORD_EVENT, {"path": "/records/one.jsonl"},
                    request_id="r1", session_id=CLAUDE_ID)
    assert listen_handoff.hold(event) == held_text(job)
    assert usage_stand_in.calls[-1] == ("stop_state", CLAUDE_ID, "/records/one.jsonl")


def test_a_session_without_the_launchers_stamp_loads_nothing(
        conn, endpoint, usage_stand_in, tmp_path):
    job = queued(conn, tmp_path)
    launched_run(conn, job)
    env = run_env(job)
    del env["MOXI_LAUNCHER_REQUEST"]
    assert listen_handoff.hold(Event("stop", "claude", CLAUDE_ID, env)) is None
    assert usage_stand_in.loads == 0


@pytest.mark.parametrize("unset", ["MOXI_USAGE_STOP_WAY_OUT", "MOXI_USAGE_STOP_HANDOFF"])
def test_a_run_without_the_queues_way_out_or_its_file_is_not_held(
        unset, conn, endpoint, usage_stand_in, tmp_path):
    job = queued(conn, tmp_path)
    launched_run(conn, job)
    env = run_env(job)
    del env[unset]
    assert listen_handoff.hold(Event("stop", "claude", CLAUDE_ID, env)) is None
    assert usage_stand_in.calls == []


def test_a_stamped_file_that_is_not_the_runs_own_is_not_held(
        conn, endpoint, usage_stand_in, tmp_path):
    job = queued(conn, tmp_path)
    launched_run(conn, job)
    env = run_env(job, MOXI_USAGE_STOP_HANDOFF=str(tick.handoff_path(job, {"n": 2})))
    assert listen_handoff.hold(Event("stop", "claude", CLAUDE_ID, env)) is None
    assert usage_stand_in.calls == []


def test_the_runs_own_file_in_another_spelling_is_held(
        conn, endpoint, usage_stand_in, tmp_path):
    job = queued(conn, tmp_path)
    launched_run(conn, job)
    own = tick.handoff_path(job, {"n": 1})
    stamped = os.path.join(own.parent, "x", os.pardir, own.name)
    env = run_env(job, MOXI_USAGE_STOP_HANDOFF=stamped)
    assert listen_handoff.hold(Event("stop", "claude", CLAUDE_ID, env)) \
        == listen_handoff.HOLD_TEXT.format(path=stamped)


def test_a_launch_that_is_no_queue_jobs_is_not_held(conn, endpoint, usage_stand_in,
                                                     tmp_path):
    job = queued(conn, tmp_path, request_id="other")
    assert listen_handoff.hold(launched_run(conn, job)) is None
    assert usage_stand_in.calls == []


@pytest.mark.parametrize("role", ["check", "merge", "plan", "review"])
def test_a_job_of_another_role_is_not_held(role, conn, endpoint, usage_stand_in, tmp_path):
    job = queued(conn, tmp_path, role=role)
    assert listen_handoff.hold(launched_run(conn, job)) is None
    assert usage_stand_in.calls == []


def test_a_build_job_without_a_hand_in_root_of_its_own_is_not_held(
        conn, endpoint, usage_stand_in, tmp_path):
    job = queued(conn, tmp_path, hand_in_root=False)
    assert listen_handoff.hold(launched_run(conn, job)) is None
    assert usage_stand_in.calls == []


def test_a_round_job_with_the_tick_stamped_round_dir_and_no_hand_in_root_row_is_not_held(
        conn, endpoint, usage_stand_in, tmp_path):
    job = queued(conn, tmp_path, hand_in_root=False)
    env = run_env(job, MOXI_USAGE_STOP_ROOT=str(tmp_path / "round"))
    launch_claude(conn, "r1", env=env, target="headless")
    assert listen_handoff.hold(Event("stop", "claude", CLAUDE_ID, env)) is None
    assert usage_stand_in.calls == []


def test_a_run_whose_marks_were_missing_is_not_held(conn, endpoint, usage_stand_in,
                                                     tmp_path):
    job = queued(conn, tmp_path, runs=[{"n": 1, "request_id": "r1", "entry": "a1",
                                        "marks_missing": "usage"}])
    assert listen_handoff.hold(launched_run(conn, job)) is None
    assert usage_stand_in.calls == []


def test_a_kept_open_slot_run_is_not_held_and_a_slot_run_is(conn, endpoint, usage_stand_in,
                                                             tmp_path):
    kept = queued(conn, tmp_path, keep_open=True)
    assert listen_handoff.hold(launched_run(conn, kept, target="slot")) is None
    assert usage_stand_in.calls == []
    other = queued(conn, tmp_path, request_id="r2", job_id="k")
    event = launched_run(conn, other, request_id="r2", session_id=NESTED_ID, target="slot")
    assert listen_handoff.hold(event) == held_text(other)


def test_a_session_started_from_inside_the_run_gets_nothing(
        conn, endpoint, usage_stand_in, tmp_path):
    job = queued(conn, tmp_path)
    event = launched_run(conn, job)
    assert listen_handoff.hold(event) == held_text(job)
    endpoint(NESTED)
    nested = Event("stop", "claude", NESTED_ID, event.env)
    assert listen_handoff.hold(nested) is None
    assert listen_handoff.hold(Event("stop", "claude", CLAUDE_ID, event.env)) is None


def test_a_later_run_reads_its_own_file_and_its_own_marks(conn, endpoint, usage_stand_in,
                                                          tmp_path):
    runs = [{"n": 1, "request_id": "r1", "entry": "a1", "marks": RUN_MARKS,
             "end": {"outcome": "context"}},
            {"n": 2, "request_id": "r2", "entry": "a1", "marks": RUN_MARKS}]
    job = queued(conn, tmp_path, runs=runs, request_id="r2")
    write_handoff(job, "state: left\n", n=1)
    event = launched_run(conn, job, n=2, request_id="r2")
    assert listen_handoff.hold(event) == held_text(job, 2)
    write_handoff(job, "state: done\n", n=2)
    assert listen_handoff.hold(event) is None


def test_a_later_run_without_marks_is_not_held_for_the_first_runs(
        conn, endpoint, usage_stand_in, tmp_path):
    runs = [{"n": 1, "request_id": "r1", "entry": "a1", "marks": RUN_MARKS},
            {"n": 2, "request_id": "r2", "entry": "a1", "marks_missing": "usage"}]
    job = queued(conn, tmp_path, runs=runs, request_id="r2")
    assert listen_handoff.hold(launched_run(conn, job, n=2, request_id="r2")) is None


@pytest.mark.parametrize("state", ["missing", "too-old"])
def test_without_usage_or_its_stop_hand_in_nothing_is_held(state, conn, endpoint, tmp_path,
                                                            monkeypatch):
    job = queued(conn, tmp_path)
    event = launched_run(conn, job)
    real = modules.load

    def load(name, *, interface=None):
        if name == "usage":
            return SimpleNamespace(ok=False, api=None, state=state)
        return real(name, interface=interface)

    monkeypatch.setattr(modules, "load", load)
    assert listen_handoff.hold(event) is None


def test_with_no_launch_log_nothing_is_held(endpoint, usage_stand_in, tmp_path):
    assert listen_handoff.hold(Event("stop", "claude", CLAUDE_ID,
                                     {**os.environ, "MOXI_LAUNCHER_REQUEST": "r1",
                                      "MOXI_USAGE_STOP_WAY_OUT": "queue",
                                      "MOXI_USAGE_STOP_HANDOFF": str(tmp_path / "1.md")})
                               ) is None
    assert usage_stand_in.calls == []


def test_another_event_is_not_held(conn, endpoint, usage_stand_in, tmp_path):
    job = queued(conn, tmp_path)
    event = launched_run(conn, job)
    event.event = "turn"
    assert listen_handoff.hold(event) is None


# -- the hold, with usage's own readers ----------------------------------------------------


def fire_notice(at: float) -> None:
    """usage's record of this session's notice, fired at `at`."""
    mark = pytest.importorskip("moxi_usage.mark")
    path = mark.state_file("claude", CLAUDE_ID)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(__import__("json").dumps({
        "schema": mark.SCHEMA,
        "readers": {mark.MAIN_READER: {mark.NOTICE: {"mark": "1x", "fired_at": at}}}}),
        encoding="utf-8")


def transcript(tmp_path, contexts):
    """A Claude record of this session, one request at each of `contexts`, in tokens."""
    sessions = pytest.importorskip("moxi_sessions.api")
    usage = sessions.testing.usage
    t = sessions.testing.ClaudeTranscript(tmp_path / "projects", session_id=CLAUDE_ID)
    for context in contexts:
        t.user("go")
        t.assistant("ok", usage=usage(input_tokens=context - 1000, cache_read=1000,
                                      cache_write=0), model="claude-opus-5-5")
    return str(t.write())


def recorded(conn, path: str) -> None:
    store.add_event(conn, listen_ready.RECORD_EVENT, {"path": path},
                    request_id="r1", session_id=CLAUDE_ID)


def mark_tokens(job, path: str) -> int:
    """The 1x mark in tokens for the record at `path`, as usage reads it."""
    stop = pytest.importorskip("moxi_usage.stop")
    found = stop.stop_state(CLAUDE_ID, harness="claude", stamps=run_env(job),
                            record_path=path, env=run_env(job))
    assert found.threshold is not None, found.reason
    return found.threshold


def test_a_fired_notice_alone_is_past_the_mark(conn, endpoint, real_usage, tmp_path):
    job = queued(conn, tmp_path)
    event = launched_run(conn, job)
    assert listen_handoff.hold(event) is None
    fire_notice(time.time())
    assert listen_handoff.hold(event) == held_text(job)


def test_a_notice_that_fired_before_the_launch_is_not_counted(conn, endpoint, real_usage,
                                                              tmp_path):
    job = queued(conn, tmp_path)
    event = launched_run(conn, job)
    fire_notice(time.time() - 3600)
    assert listen_handoff.hold(event) is None


def test_a_queue_stops_latch_alone_is_past_the_mark(conn, endpoint, real_usage, tmp_path):
    job = queued(conn, tmp_path)
    event = launched_run(conn, job)
    assert real_usage.latch("claude", CLAUDE_ID, mark="1.5x", tokens=300_000,
                            threshold=290_000, model="claude-opus-5-5",
                            at=time.time(), purpose=real_usage.QUEUE)
    assert listen_handoff.hold(event) == held_text(job)


def test_a_request_at_the_mark_in_the_record_alone_is_past_it(conn, endpoint, real_usage,
                                                              tmp_path):
    job = queued(conn, tmp_path)
    event = launched_run(conn, job)
    under = (40_000,) * 4
    path = transcript(tmp_path, under)
    recorded(conn, path)
    assert listen_handoff.hold(event) is None
    limit = mark_tokens(job, path)
    assert limit > 40_000
    transcript(tmp_path, (*under, limit))
    assert listen_handoff.hold(event) == held_text(job)


def test_a_record_that_cannot_be_found_holds_nothing(conn, endpoint, real_usage, tmp_path):
    job = queued(conn, tmp_path)
    assert listen_handoff.hold(launched_run(conn, job)) is None


def test_turns_asks_the_row_and_gets_the_text_at_a_stop(conn, endpoint, usage_stand_in,
                                                        tmp_path):
    turns_listeners = pytest.importorskip("moxi_turns.listeners")
    results = pytest.importorskip("moxi_turns.results")
    job = queued(conn, tmp_path)
    event = launched_run(conn, job)
    [row] = [one for one in listeners.LISTENERS if one[0] == ("stop",)]
    registry = turns_listeners.Registry(listeners=(
        turns_listeners.Listener("launcher", frozenset(row[0]), row[1]),))
    asked = results.SessionEvent("stop", "claude", CLAUDE_ID, env=event.env, turn_id="t1")
    assert turns_listeners.ask(registry, asked, 10.0) == held_text(job)


# -- what a build job is -------------------------------------------------------------------


def a_job(tmp_path, role: str | None = "build", *, hand_in_root: bool = True,
          command: bool = False):
    brief = build_brief(tmp_path, role) if role else "Do the work.\n"
    settings = {"hand_in_root": str(tmp_path)} if hand_in_root else {}
    return SimpleNamespace(is_command=command, settings=settings, brief=brief)


@pytest.mark.parametrize("role", ["build", "fix"])
def test_a_build_or_fix_job_with_its_own_hand_in_root_is_a_build_job(role, tmp_path):
    assert round_step.is_build_job(a_job(tmp_path, role)) is True


@pytest.mark.parametrize("found", [
    {"role": "check"}, {"role": "merge"}, {"role": "plan"}, {"role": "review"},
    {"role": None}, {"hand_in_root": False}, {"command": True},
])
def test_any_other_job_is_no_build_job(found, tmp_path):
    assert round_step.is_build_job(a_job(tmp_path, **found)) is False
