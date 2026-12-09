"""Facilitate mode: the switch file, the connector's own `facilitate` tool, the reminder
every reply of a call under a switched-on grant carries, and what status and the call log
show of it."""

from __future__ import annotations

import json
import logging
import os
import sys

import pytest

from moxi_connector import facilitate
from moxi_connector.facilitate import REMINDER, Switches

A, B, C = "0a1b2c3d", "1b2c3d4e", "2c3d4e5f"


def _stored(switches: Switches):
    return json.loads(switches.path.read_bytes())


# -- the switch file -------------------------------------------------------------------------

def test_the_file_sits_under_the_connectors_state_dir():
    from moxi.paths import Layout

    assert facilitate.facilitate_path() == (
        Layout("connector").state_dir() / "facilitate" / "facilitate.json")
    assert Switches().path == facilitate.facilitate_path()


def test_a_missing_file_an_empty_list_and_an_unlisted_grant_read_as_off():
    switches = Switches()
    assert not switches.path.exists()
    assert not switches.is_on(A) and switches.view().readable
    switches.path.parent.mkdir(parents=True)
    switches.path.write_text('{"on": []}')
    assert not switches.is_on(A) and switches.view().readable
    switches.path.write_text(json.dumps({"on": [B]}))
    assert not switches.is_on(A) and switches.is_on(B)
    assert not switches.is_on(None)


def test_switching_on_writes_the_sorted_list_once_privately():
    switches = Switches()
    switches.turn(B, on=True)
    switches.turn(A, on=True)
    switches.turn(B, on=True)
    assert _stored(switches) == {"on": [A, B]}
    assert switches.is_on(A) and switches.is_on(B)
    if os.name == "posix":
        assert switches.path.parent.stat().st_mode & 0o777 == 0o700
        assert switches.path.stat().st_mode & 0o777 == 0o600


def test_switching_off_removes_the_one_id():
    switches = Switches()
    for gid in (A, B, C):
        switches.turn(gid, on=True)
    switches.turn(B, on=False)
    assert _stored(switches) == {"on": [A, C]}
    assert not switches.is_on(B) and switches.is_on(A)
    switches.turn(B, on=False)
    assert _stored(switches) == {"on": [A, C]}


def test_a_switch_call_drops_the_ids_that_name_no_live_grant():
    switches = Switches()
    for gid in (A, B, C):
        switches.turn(gid, on=True)
    switches.turn(A, on=True, live={A, C})
    assert _stored(switches) == {"on": [A, C]}
    switches.turn(A, on=False, live={A})
    assert _stored(switches) == {"on": []}
    # The caller's own id is kept on whatever `live` says.
    switches.turn(B, on=True, live=set())
    assert _stored(switches) == {"on": [B]}


def test_the_reader_reads_again_only_when_the_stamp_changes(monkeypatch):
    mine, other = Switches(), Switches()
    mine.turn(A, on=True)
    reads = []
    real = mine.view

    def counted():
        before = mine._stamp
        found = real()
        if mine._stamp != before:
            reads.append(mine._stamp)
        return found

    monkeypatch.setattr(mine, "view", counted)
    assert mine.is_on(A)
    assert mine.is_on(A) and not mine.is_on(B)
    assert len(reads) == 1
    other.turn(B, on=True)
    assert mine.is_on(B)
    assert len(reads) == 2
    assert mine.is_on(B) and mine.is_on(A)
    assert len(reads) == 2


def test_its_own_write_resets_the_stamp():
    switches = Switches()
    switches.turn(A, on=True)
    assert switches.is_on(A)
    switches.turn(A, on=False)
    assert not switches.is_on(A)


@pytest.mark.parametrize("garbled", [b"{not json", b"[]", b'{"on": "0a1b2c3d"}',
                                     b'{"on": [1, 2]}', b'{"on": [""]}', b"",
                                     b'{"on": [{"id": "0a1b2c3d"}]}'])
def test_a_file_that_does_not_read_is_all_off_logged_once_and_replaced(garbled, caplog):
    switches = Switches()
    switches.path.parent.mkdir(parents=True)
    switches.path.write_bytes(garbled)
    with caplog.at_level(logging.ERROR, logger="moxi.connector.facilitate"):
        assert not switches.is_on(A)
        assert not switches.is_on("0a1b2c3d")
        view = switches.view()
    assert not view.readable and view.on == frozenset()
    assert len(caplog.records) == 1
    # A change of the file is logged again.
    switches.path.write_bytes(garbled + b" ")
    with caplog.at_level(logging.ERROR, logger="moxi.connector.facilitate"):
        assert not switches.is_on(A)
        switches.view()
    assert len(caplog.records) == 2
    switches.turn(B, on=True)
    assert _stored(switches) == {"on": [B]}
    assert switches.view().readable and switches.is_on(B)


def test_the_file_holds_grant_ids_only():
    switches = Switches()
    switches.turn(A, on=True, live={A, B})
    switches.turn(B, on=True, live={A, B})
    data = _stored(switches)
    assert list(data) == ["on"]
    assert data["on"] == [A, B]
    raw = switches.path.read_text()
    for word in ("token", "label", "session", "phone"):
        assert word not in raw


def test_the_reminder_is_the_fixed_text():
    assert REMINDER == (
        "Facilitate mode is on: you are only passing words between the user and the "
        "agents. Give the user each agent's words as they are, and give the agents the "
        "user's words as they are. Don't add your own opinions unless the user asks for "
        "them.")


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits")
def test_an_unwritable_state_dir_raises_and_leaves_the_file():
    switches = Switches()
    switches.turn(A, on=True)
    before = switches.path.read_bytes()
    switches.path.parent.chmod(0o500)
    try:
        with pytest.raises(OSError):
            switches.turn(B, on=True)
    finally:
        switches.path.parent.chmod(0o700)
    assert switches.path.read_bytes() == before
