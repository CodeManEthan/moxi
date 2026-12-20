"""A Pi fork: its parent named by the session file the parent's ready recorded, the wait
for that file to hold a conversation (a line cut mid-write doesn't count), `no-parent-file`
past the bound, `no-record-file` with none recorded, and the model pinned from the file."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import launcher_fake_turns as fake_turns
from moxi_launcher import catalog, fork, listen_ready, store

pi_reader = pytest.importorskip("moxi_sessions.pi")
SESSIONS = SimpleNamespace(pi=pi_reader)
PARENT = "0c9e17c5-0000-4000-8000-000000000001"
HEADER = {"type": "session", "version": 3, "id": PARENT,
          "timestamp": "2026-12-16T00:00:00.000Z", "cwd": "/work"}
USER = {"type": "message", "id": "e1", "parentId": None,
        "timestamp": "2026-12-16T00:00:01.000Z",
        "message": {"role": "user", "content": "look around"}}
ASSISTANT = {"type": "message", "id": "e2", "parentId": "e1",
             "timestamp": "2026-12-16T00:00:02.000Z",
             "message": {"role": "assistant", "provider": "anthropic",
                         "model": "claude-haiku-4-5", "api": "anthropic-messages",
                         "content": [{"type": "text", "text": "done"}],
                         "usage": {"input": 3, "output": 1}}}


@pytest.fixture(autouse=True)
def no_turns(monkeypatch):
    fake_turns.hide(monkeypatch)


def lines(*entries) -> str:
    return "".join(json.dumps(entry) + "\n" for entry in entries)


def launched(tmp_path: Path, *, record: str | None, model: str = "") -> None:
    conn = store.connect()
    try:
        values = {"harness": "pi", "cwd": str(tmp_path)}
        if model:
            values["model"] = model
        store.insert(conn, request_id="r1", by="ann", harness="pi", target="slot",
                     cwd=str(tmp_path), values=values, argv=["pi"], env={}, posture="",
                     session_id=PARENT)
        if record is not None:
            store.add_event(conn, listen_ready.RECORD_EVENT, {"path": record},
                            request_id="r1", session_id=PARENT)
    finally:
        conn.close()


def stub_launch(seen: list):
    def launch(request, env=None, warn=None):
        seen.append(request)
        return SimpleNamespace(session_id="child-1", duplicate=False, request_id="r2")
    return launch


def test_the_parent_file_comes_from_the_ready_record_and_pins_the_model(tmp_path):
    parent = tmp_path / "parent.jsonl"
    parent.write_text(lines(HEADER, USER, ASSISTANT), encoding="utf-8")
    launched(tmp_path, record=str(parent))
    seen: list = []
    _result, forked = fork.start(PARENT, target="slot", launch=stub_launch(seen),
                                 sessions=SESSIONS)
    assert forked == PARENT and seen[0].fork_of == PARENT
    assert seen[0].model_pin == "anthropic/claude-haiku-4-5"
    assert fork.recorded_file(PARENT) == str(parent)


def test_a_row_named_model_wins_over_the_file(tmp_path):
    parent = tmp_path / "parent.jsonl"
    parent.write_text(lines(HEADER, USER, ASSISTANT), encoding="utf-8")
    launched(tmp_path, record=str(parent), model="openai/gpt-5")
    seen: list = []
    fork.start(PARENT, target="slot", launch=stub_launch(seen), sessions=SESSIONS)
    assert seen[0].model_pin is None


def test_no_record_file_is_refused_before_anything_launches(tmp_path):
    launched(tmp_path, record=None)
    seen: list = []
    with pytest.raises(catalog.Refused) as refused:
        fork.start(PARENT, target="slot", launch=stub_launch(seen), sessions=SESSIONS)
    assert refused.value.code == "no-record-file"
    assert refused.value.hint == "the parent has not started a Pi session yet"
    assert seen == []


def test_a_header_alone_or_a_message_cut_mid_line_is_no_conversation(tmp_path):
    parent = tmp_path / "parent.jsonl"
    parent.write_text(lines(HEADER), encoding="utf-8")
    assert not fork.parent_ready(str(parent), pi_reader)
    parent.write_text(lines(HEADER) + json.dumps(USER)[:40], encoding="utf-8")
    assert not fork.parent_ready(str(parent), pi_reader)
    assert not fork.parent_ready(str(tmp_path / "missing.jsonl"), pi_reader)
    parent.write_text(lines(HEADER, USER), encoding="utf-8")
    assert fork.parent_ready(str(parent), pi_reader)


def test_the_wait_ends_when_the_parent_writes_its_conversation(tmp_path):
    parent = tmp_path / "parent.jsonl"
    now = [0.0]
    slept: list[float] = []

    def sleep(step):
        slept.append(step)
        now[0] += step
        if len(slept) == 3:
            parent.write_text(lines(HEADER, USER), encoding="utf-8")

    fork.wait_parent(str(parent), pi_reader, wait_s=30.0, step_s=0.2,
                     clock=lambda: now[0], sleep=sleep)
    assert len(slept) == 3


def test_past_the_bound_the_fork_is_refused_no_parent_file(tmp_path):
    parent = tmp_path / "parent.jsonl"
    parent.write_text(lines(HEADER), encoding="utf-8")
    now = [0.0]

    def sleep(step):
        now[0] += step

    with pytest.raises(catalog.Refused) as refused:
        fork.wait_parent(str(parent), pi_reader, wait_s=fork.PARENT_FILE_WAIT_S,
                         step_s=1.0, clock=lambda: now[0], sleep=sleep)
    assert refused.value.code == "no-parent-file"
    assert refused.value.problem == (f"the parent's session file {parent} holds no "
                                     "conversation yet")
    assert refused.value.hint == "fire the child once its first prompt is under way"
    assert now[0] == pytest.approx(fork.PARENT_FILE_WAIT_S)
