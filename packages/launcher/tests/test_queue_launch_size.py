"""A continued run's launch past a size limit (`common.check_sizes`): the queue launches
it once more with the hand-off given by its path, as one line (`first.HANDOFF_BY_PATH`),
and holds the job, naming the sizes, when that is still past a limit. A first run whose
brief alone is too long is refused as before, and a launch within the limits is
unchanged. The sizes come from this system's limit: the launch log's cap, or on Windows
the command line's."""
from __future__ import annotations

import dataclasses
import os
import uuid
from types import SimpleNamespace

import pytest

from moxi import store as core_store

from moxi_launcher import api, catalog, first, queue, queue_store, store, targets, tick
from moxi_launcher.compose import common
from test_tick import (Launcher, Usage, add, end_row, find, notice_texts,
                       write_rotation)

#: The limit a launch's composed command line passes first on this system.
LIMIT = common.WINDOWS_LINE if os.name == "nt" else store.CAP


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True})


@pytest.fixture
def usage():
    return Usage()


class Sizing(Launcher):
    """The launcher's `launch` stand-in that composes each request as a launch would
    (`api.preview`) and lets its refusal through, writing the row only for a request
    that composes."""

    def __init__(self) -> None:
        super().__init__()
        self.compositions: list = []
        self.refused: list[BaseException] = []

    def __call__(self, request, *, env=None):
        self.requests.append(request)
        minted = (dataclasses.replace(request, session_id=str(uuid.uuid4()))
                  if request.session_id is None else request)
        try:
            composed = api.preview(minted, env=env)
        except (catalog.Refused, core_store.StoreError) as exc:
            self.refused.append(exc)
            raise
        self.compositions.append(composed)
        conn = store.connect()
        try:
            store.insert(conn, request_id=request.request_id, by="queue",
                         harness=request.typed["harness"], target=request.typed["target"],
                         cwd=request.cwd, values={}, argv=self.argv, env={},
                         posture="go", session_id=minted.session_id)
            targets._on_started(conn, request.request_id, os.getpid())
        finally:
            conn.close()
        return SimpleNamespace(state="started", target=request.typed["target"],
                               reason=None)


def continued(usage, tmp_path, *, brief_chars: int, handoff_chars: int):
    """Job `j` with a brief of `brief_chars`, its first run launched without composing
    and left with a hand-off of `handoff_chars`; then its next tick on `Sizing`.
    Returns the job after that tick, the launcher and the hand-off's path."""
    brief = tmp_path / "job.md"
    brief.write_text("b" * brief_chars + "\n")
    write_rotation(("a1", "claude", 1))
    add(brief, tmp_path, "--id", "j", "--notify", "lead")
    tick.tick(room_api=usage, teller=None, launch=Launcher())
    job = find("j")
    assert job.state == "running"
    handoff = tick.handoff_path(job, job.last_run)
    handoff.write_text("state: left\n\n" + "h" * handoff_chars + "\n")
    end_row(job.request_id, 0)
    launcher = Sizing()
    tick.tick(room_api=usage, teller=None, launch=launcher)
    return find("j"), launcher, handoff


def first_turn(composition) -> str:
    """The longest word of a composed launch: its first turn."""
    return max(composition.argv, key=len)


def test_a_continued_run_past_the_limit_is_given_its_hand_off_by_path(usage, tmp_path):
    job, launcher, handoff = continued(usage, tmp_path, brief_chars=LIMIT // 4,
                                       handoff_chars=LIMIT)
    assert job.state == "running", (job.state, job.reason)
    [with_text, by_path] = launcher.requests
    assert not with_text.handoff_by_path and by_path.handoff_by_path
    assert with_text.request_id == by_path.request_id
    assert isinstance(launcher.refused[0], (store.TooLarge, common.TooLong))
    [composed] = launcher.compositions
    turn = first_turn(composed)
    assert first.HANDOFF_BY_PATH.format(path=handoff) in turn
    assert "h" * 100 not in turn and "b" * (LIMIT // 4) in turn
    assert len(job.runs) == 2 and job.runs[-1]["handoff_by_path"] is True
    assert job.request_id == by_path.request_id


def test_a_continued_run_still_past_the_limit_is_held_naming_the_sizes(usage, tmp_path):
    job, launcher, _ = continued(usage, tmp_path, brief_chars=LIMIT - 200,
                                 handoff_chars=LIMIT)
    assert job.state == "held"
    assert len(launcher.requests) == 2 and launcher.compositions == []
    assert len(job.runs) == 1 and job.settings["held_from"] == "continuing"
    for refused in launcher.refused:
        assert f"is {refused.size} " in job.reason
    assert "moxi launcher queue release j" in job.reason
    [text] = notice_texts(job.seq)[-1:]
    assert "held by the queue" in text and job.reason in text
    conn = store.connect()
    try:
        held = queue_store.last_event(conn, job.seq, "held")
    finally:
        conn.close()
    assert held.detail["by"] == "queue" and held.detail["from"] == "continuing"
    queue.release("j")
    assert find("j").state == "continuing"


def test_a_first_run_whose_brief_is_past_the_limit_fails_as_before(usage, tmp_path):
    brief = tmp_path / "job.md"
    brief.write_text("b" * (LIMIT - 200) + "\n")
    write_rotation(("a1", "claude", 1))
    add(brief, tmp_path, "--id", "j", "--notify", "lead")
    launcher = Sizing()
    tick.tick(room_api=usage, teller=None, launch=launcher)
    job = find("j")
    assert job.state == "failed"
    [request] = launcher.requests
    assert not request.handoff_by_path


def test_a_continued_run_within_the_limits_carries_its_hand_off_text(usage, tmp_path):
    job, launcher, handoff = continued(usage, tmp_path, brief_chars=100,
                                       handoff_chars=100)
    assert job.state == "running"
    [request] = launcher.requests
    assert not request.handoff_by_path and request.typed["handoff"] == str(handoff)
    [composed] = launcher.compositions
    turn = first_turn(composed)
    assert "h" * 100 in turn and first.HANDOFF_BY_PATH.split("{")[0] not in turn
    assert "handoff_by_path" not in job.runs[-1]
