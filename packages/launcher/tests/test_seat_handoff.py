"""A seat's newest handoff file (`seat_handoff`) and whether a session's start shows its
seat nothing (`start_skipped`), the reads interface 15 offers."""

from __future__ import annotations

import os

import pytest

from moxi import modules
from moxi_launcher import api, handoffs, listeners, module, store


@pytest.fixture(autouse=True)
def without_notes(monkeypatch):
    """notes not installed: the handoff folder is the launcher's own."""
    real = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name != "notes" and real(name))


def written(where, name: str, at_s: float):
    path = where / name
    path.write_text("state: left\n", encoding="utf-8")
    os.utime(path, (at_s, at_s))
    return path


def launched(rid: str, **fields):
    conn = store.connect()
    try:
        base = {"by": "ann", "harness": "codex", "target": "terminal", "cwd": "/work",
                "values": {}, "argv": ["claude"], "env": {}, "posture": "",
                "at": "2026-12-01T00:00:00Z"}
        store.insert(conn, request_id=rid, **{**base, **fields})
    finally:
        conn.close()


def test_interface_15_offers_both_reads():
    assert 15 in module.INTERFACES
    assert {"seat_handoff", "start_skipped"} <= set(api.__all__)


def test_a_seats_newest_handoff_is_by_its_name_and_its_time_by_the_files_last_write(
        tmp_path):
    where = handoffs.own_handoffs_dir()
    written(where, "2026-12-20-lead.md", 1_766_000_000)
    newest = written(where, "2026-12-21-lead-2.md", 1_766_100_000)
    written(where, "2026-12-21-lead.md", 1_766_200_000)
    written(where, "2026-12-22-other.md", 1_766_300_000)
    found = api.seat_handoff("lead", cwd=tmp_path)
    assert found == {"path": str(newest), "written_at": "2025-12-18T23:20:00.000000Z"}


def test_a_seat_with_no_handoff_or_a_key_that_cant_be_one_has_none(tmp_path):
    handoffs.own_handoffs_dir()
    assert api.seat_handoff("lead", cwd=tmp_path) is None
    assert api.seat_handoff("../up", cwd=tmp_path) is None


def test_reading_a_seats_handoff_marks_nothing_picked(tmp_path):
    where = handoffs.own_handoffs_dir()
    written(where, "2026-12-21-lead.md", 1_766_100_000)
    launched("r-1", identity="lead")
    assert api.seat_handoff("lead", cwd=tmp_path) is not None
    conn = store.connect()
    try:
        assert handoffs.waiting(conn, where, "lead") is not None
    finally:
        conn.close()


def test_a_seat_notes_gives_no_handoffs_dir_has_none(tmp_path, monkeypatch):
    def no_handoffs_dir(*_args, **_kwargs):
        raise handoffs.NoNotesDir("/here")

    monkeypatch.setattr(handoffs, "handoff_dir_of_key", no_handoffs_dir)
    assert api.seat_handoff("lead", cwd=tmp_path) is None


def test_a_session_with_no_stamp_or_launch_shows_its_seat_lines():
    assert api.start_skipped({}) is False
    assert api.start_skipped({listeners.REQUEST_ENV: "r-none"}) is False
    launched("r-0")
    assert api.start_skipped({listeners.REQUEST_ENV: "r-none"}) is False


@pytest.mark.parametrize("fields, skipped", [
    ({"target": "headless"}, True),
    ({"fork_of": "s-parent"}, True),
    ({}, False),
])
def test_a_headless_launch_and_a_fork_skip_the_seat_lines(fields, skipped):
    launched("r-1", **fields)
    assert api.start_skipped({listeners.REQUEST_ENV: "r-1"}) is skipped


def test_a_session_started_inside_a_launch_another_endpoint_holds_is_skipped(monkeypatch):
    launched("r-1")
    conn = store.connect()
    try:
        conn.execute("UPDATE launches SET endpoint = ? WHERE request_id = ?",
                     ("4242@1.0", "r-1"))
        conn.commit()
    finally:
        conn.close()
    env = {listeners.REQUEST_ENV: "r-1"}
    monkeypatch.setattr(store, "endpoint_gone", lambda held: False)
    assert api.start_skipped(env) is True
    monkeypatch.setattr(listeners, "endpoint_id", lambda: "4242@1.0")
    assert api.start_skipped(env) is False
    monkeypatch.setattr(listeners, "endpoint_id", lambda: "1@1.0")
    monkeypatch.setattr(store, "endpoint_gone", lambda held: True)
    assert api.start_skipped(env) is False
