"""Revoking a granted sender, by hand and when its claim has ended.

`revoke_grant` frees the name. The reconcile of send-only names, which the daemon
runs at start and the doctor runs too, revokes a grant still unclaimed past its
bound, one whose claiming process is proved gone, or one whose launch has ended.
"""

from __future__ import annotations

import inspect
import logging
import os
import re
import sqlite3
from types import SimpleNamespace

import pytest
from moxi.store import transaction

from moxi_comms import api, grants, reserved, secrets, store
from moxi_comms.bindings import stamp
from moxi_comms.daemon import Daemon
from moxi_comms.paths import comms_db
from moxi_comms.store import open_read, open_write

NAME = "builder-subconscious@acme"
STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def write(sql, params=()):
    conn = open_write()
    try:
        with transaction(conn):
            conn.execute(sql, params)
    finally:
        conn.close()


def rows():
    conn = open_read()
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM grants ORDER BY id")]
    finally:
        conn.close()


def grant(launch="launch-1", unclaimed_s=30):
    return api.grant_sender("builder@acme", "subconscious", launch,
                            unclaimed_s=unclaimed_s)


def sweep(**kw):
    """One sweep. A launch list that says nothing has ended, unless the test gives one."""
    kw.setdefault("launches", lambda: None)
    conn = open_write()
    try:
        return grants.sweep(conn, **kw)
    finally:
        conn.close()


def reconcile(**kw):
    kw.setdefault("launches", lambda: None)
    return reserved.reconcile(declared={}, words={}, chain=secrets.from_config(), **kw)


class Start:
    """A process view whose every pid has one start time."""

    def __init__(self, token):
        self.token = token

    def stat(self, pid):
        return (1, self.token)


class Gone:
    """A process view that proves every pid gone."""

    def stat(self, pid):
        return None

    def gone(self, pid):
        return True


class Unsure:
    """A process view that cannot prove a pid gone."""

    root = ""

    def stat(self, pid):
        return None

    def gone(self, pid):
        return False


class Raising:
    """A process view whose read fails."""

    def stat(self, pid):
        raise OSError("unread")


def age(grant_id, at):
    write("UPDATE grants SET granted_at = ? WHERE id = ?", (stamp(at), grant_id))


# --------------------------------------------------------------------------- revoke_grant

def test_revoke_grant_takes_the_grant_id():
    params = inspect.signature(api.revoke_grant).parameters
    assert list(params) == ["grant_id"]


def test_revoke_grant_frees_the_name(caplog):
    got = api.claim(grant())
    with caplog.at_level(logging.DEBUG, logger="comms.grants"):
        api.revoke_grant(got.grant_id)
    row = rows()[0]
    assert row["revoked"] == 1 and STAMP.match(row["revoked_at"])
    assert got.credential not in caplog.text
    assert got.grant_id in caplog.text and got.name in caplog.text
    again = grant(launch="later")
    assert again != got.grant_id
    assert [r["id"] for r in rows() if not r["revoked"]] == [again]


def test_a_second_revoke_and_an_unknown_id_do_nothing():
    grant_id = grant()
    grants.revoke_grant(grant_id, clock=lambda: 5000)
    before = rows()
    assert before[0]["revoked_at"] == stamp(5000)
    api.revoke_grant(grant_id)
    api.revoke_grant("missing")
    assert rows() == before


def test_an_empty_id_and_a_non_string_write_nothing():
    with pytest.raises(ValueError):
        api.revoke_grant(None)
    api.revoke_grant("")
    assert not store.path().exists()


# --------------------------------------------------------------------------- the sweep

def test_a_claimed_grant_whose_process_is_gone_is_revoked(caplog):
    got = grants.claim(grant(), proc=Start("start-token"))
    with caplog.at_level(logging.DEBUG, logger="comms.grants"):
        found = sweep(proc=Gone())
    assert found == [(got.grant_id, NAME, "its claiming process is gone")]
    assert rows()[0]["revoked"] == 1
    assert got.credential not in caplog.text
    assert grant(launch="later")


def test_a_missing_start_is_not_a_changed_start():
    """A start time that could not be read at the claim is not proof the process
    ended when a later read succeeds and reports some other start."""
    grants.claim(grant(), proc=Raising())
    assert rows()[0]["claim_started"] is None
    assert rows()[0]["claim_pid"] == os.getpid()
    assert sweep(proc=Start("a-different-start")) == []
    assert rows()[0]["revoked"] == 0


def test_a_stored_start_that_no_longer_matches_is_revoked():
    got = grants.claim(grant(), proc=Start("start-token"))
    found = sweep(proc=Start("other-start"))
    assert found == [(got.grant_id, NAME, "its claiming process is gone")]


def test_a_read_that_fails_does_not_revoke():
    grants.claim(grant(), proc=Start("start-token"))
    assert sweep(proc=Raising()) == []
    assert rows()[0]["revoked"] == 0


def test_a_missing_start_that_cannot_be_proved_gone_stands():
    grants.claim(grant(), proc=Raising())
    assert sweep(proc=Raising()) == []
    assert sweep(proc=Unsure()) == []
    assert rows()[0]["revoked"] == 0


def test_a_missing_start_whose_pid_is_proved_gone_is_revoked():
    got = grants.claim(grant(), proc=Raising())
    found = sweep(proc=Gone())
    assert found == [(got.grant_id, NAME, "its claiming process is gone")]


def test_a_claim_with_no_pid_is_not_revoked_for_its_process():
    grants.claim(grant(), proc=Start("start-token"))
    write("UPDATE grants SET claim_pid = NULL")
    assert sweep(proc=Gone()) == []
    assert rows()[0]["revoked"] == 0


def test_a_process_that_still_has_its_start_stands():
    grants.claim(grant(unclaimed_s=10_000), proc=Start("start-token"))
    assert sweep(proc=Start("start-token")) == []
    assert rows()[0]["revoked"] == 0


def test_an_unclaimed_grant_just_past_its_bound_is_revoked_and_one_at_it_stands():
    grant_id = grant(unclaimed_s=10)
    age(grant_id, 1000)
    assert sweep(clock=lambda: 1010) == []
    got = grants.claim(grant_id, clock=lambda: 1010, proc=Start("start-token"))
    assert got.credential
    # A second name, so the one claimed at its bound can stay while this one passes it.
    late = api.grant_sender("other@acme", "subconscious", "late", unclaimed_s=10)
    age(late, 1000)
    found = sweep(clock=lambda: 1010.001, proc=Start("start-token"))
    assert found == [(late, "other-subconscious@acme", "it was unclaimed past its bound")]
    by_id = {row["id"]: row for row in rows()}
    assert by_id[grant_id]["revoked"] == 0
    assert by_id[late]["revoked"] == 1


def test_a_stamp_that_cannot_be_read_is_not_past():
    grant_id = grant(unclaimed_s=1)
    write("UPDATE grants SET granted_at = 'not-a-stamp' WHERE id = ?", (grant_id,))
    assert sweep(clock=lambda: 4_102_444_800) == []
    assert rows()[0]["revoked"] == 0


def test_a_launch_listed_as_ended_is_revoked_inside_its_bound():
    grant_id = grant(launch="launch-9", unclaimed_s=10_000)
    found = sweep(launches=lambda: {"launch-9"}, proc=Gone())
    assert found == [(grant_id, NAME, "its launch has ended")]
    assert grant(launch="later")


def test_a_live_claim_whose_launch_has_ended_is_revoked_for_the_launch():
    got = grants.claim(grant(launch="launch-9", unclaimed_s=10_000),
                       proc=Start("start-token"))
    found = sweep(proc=Start("start-token"), launches=lambda: {"launch-9"})
    assert found == [(got.grant_id, NAME, "its launch has ended")]


def test_a_launch_and_a_gone_process_are_both_named():
    got = grants.claim(grant(launch="launch-9"), proc=Start("start-token"))
    found = sweep(proc=Gone(), launches=lambda: {"launch-9"})
    assert found == [(got.grant_id, NAME,
                      "its launch has ended; its claiming process is gone")]


def test_a_launch_that_is_not_listed_or_cannot_be_read_stands():
    grant(launch="launch-9", unclaimed_s=10_000)

    def boom():
        raise RuntimeError("busy")

    assert sweep(launches=lambda: {"other"}) == []
    assert sweep(launches=boom) == []
    assert sweep(launches=lambda: None) == []
    assert rows()[0]["revoked"] == 0


def test_the_launcher_list_keeps_a_launch_it_shows_as_ended(monkeypatch):
    seen = {}

    class Running:
        def __init__(self, request_id, *, live):
            self.request_id = request_id
            self.live = live

    class Api:
        def running(self, *, live_only=True, limit=200, timeout_s=1.0):
            assert live_only is False
            return (Running("live-1", live=True), Running("dead-1", live=False),
                    Running("", live=False), Running(None, live=False))

    class Found:
        state = "present"
        api = Api()

    def load(name, interface=None):
        seen["name"] = name
        seen["interface"] = interface
        return Found()

    monkeypatch.setattr("moxi.modules.load", load)
    assert grants.ended_launch_ids() == {"dead-1"}
    assert seen == {"name": "launcher", "interface": 2}


def test_the_launcher_list_says_nothing_when_it_cannot_be_read(monkeypatch):
    class Found:
        state = "absent"
        api = None

    monkeypatch.setattr("moxi.modules.load", lambda name, interface=None: Found())
    assert grants.ended_launch_ids() is None

    class Broken:
        state = "present"
        api = None

    monkeypatch.setattr("moxi.modules.load", lambda name, interface=None: Broken())
    assert grants.ended_launch_ids() is None

    class Api:
        def running(self, *, live_only=True, limit=200, timeout_s=1.0):
            raise RuntimeError("busy")

    class Up:
        state = "present"
        api = Api()

    monkeypatch.setattr("moxi.modules.load", lambda name, interface=None: Up())
    assert grants.ended_launch_ids() is None


# --------------------------------------------------------------------------- reconcile, doctor, daemon start

def test_reconcile_revokes_a_grant_just_past_its_bound_and_not_at_it():
    grant_id = grant(unclaimed_s=10)
    age(grant_id, 1000)
    assert reconcile(clock=lambda: 1010).grants_revoked == []
    assert rows()[0]["revoked"] == 0
    result = reconcile(clock=lambda: 1010.001)
    assert result.grants_revoked == [(grant_id, NAME, "it was unclaimed past its bound")]
    assert result.lines == [
        f"granted sender {NAME} revoked: it was unclaimed past its bound"]
    assert rows()[0]["revoked"] == 1
    assert grant(launch="later")


def test_reconcile_leaves_a_live_claim_whose_launch_cannot_be_ended():
    api.claim(grant(unclaimed_s=100_000))
    assert rows()[0]["claim_pid"] == os.getpid()
    result = reconcile()
    assert result.grants_revoked == []
    assert rows()[0]["revoked"] == 0


def test_the_doctor_reports_a_grant_it_revoked():
    grant_id = grant(unclaimed_s=10)
    age(grant_id, 1000)
    found = [row for row in reserved.doctor_rows(
        declared={}, words={}, chain=secrets.from_config(), launches=lambda: None)
        if row.name == "granted"]
    assert len(found) == 1
    row = found[0]
    assert (row.module, row.state, row.fix) == ("comms", "ok", None)
    assert row.detail == (f"{NAME} was revoked (it was unclaimed past its bound), "
                          "so the name is free")
    assert rows()[0]["revoked"] == 1


def test_the_daemons_start_reconcile_revokes_a_grant_past_its_bound(caplog):
    grant_id = grant(unclaimed_s=10)
    age(grant_id, 1000)
    with caplog.at_level(logging.INFO, logger="comms.daemon"):
        Daemon._reconcile_reserved(SimpleNamespace(db_path=comms_db()))
    assert rows()[0]["revoked"] == 1
    assert f"granted sender {NAME} revoked" in caplog.text
