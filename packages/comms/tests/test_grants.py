"""Granted senders: comms forms the name, keeps the grant, and refuses a name or a word
something already holds. While the grant stands, no session binds the name, no program
registers it and nobody mails it."""

from __future__ import annotations

import hashlib
import inspect
import logging
import os
import re
import sqlite3
from pathlib import Path

import pytest
from moxi.store import transaction

from moxi_comms import api, grants, reserved, store, wire
from moxi_comms.bindings import stamp
from moxi_comms.client import DaemonClient, DaemonError
from moxi_comms.membership import DEFAULT_PROC
from moxi_comms.paths import daemon_socket
from moxi_comms.store import open_read, open_write
from moxi_comms.store import schema as schema_mod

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


def hold_binding(qualified, *, released=False):
    name, _, scope = qualified.partition("@")
    write("INSERT INTO bindings(qualified, name, scope, tier, adapter, bound_at, "
          "released_at, kind) VALUES (?, ?, ?, 'chosen', 'claude', 't', ?, 'session')",
          (qualified, name, scope or "global", "t" if released else None))


def hold_send_only(qualified, *, freed=False):
    write("INSERT INTO reserved(name, module, token_hash, state, reserved_at, freed_at, "
          "holder) VALUES (?, 'pager', 'h', 'active', 't', ?, 'module')",
          (qualified, "t" if freed else None))


def declare_word(word="subconscious", *, freed=False):
    write("INSERT INTO scoped(word, module, declared_by, description, state, "
          "declared_at, freed_at) VALUES (?, 'turns', 'turns', "
          "'a child reports to its parent', 'active', 't', ?)",
          (word, "t" if freed else None))


def grant(recipient="builder@acme", word="subconscious", launch="launch-1",
          unclaimed_s=30):
    return api.grant_sender(recipient, word, launch, unclaimed_s=unclaimed_s)


def bind(**kw):
    client = DaemonClient(daemon_socket()).connect()
    try:
        return client.bind(**kw)
    finally:
        client.close()


# --------------------------------------------------------------------------- the grant

def test_grant_sender_takes_the_recipient_the_word_the_launch_and_a_bound():
    params = inspect.signature(api.grant_sender).parameters
    assert list(params) == ["recipient", "word", "launch", "unclaimed_s"]
    assert params["unclaimed_s"].kind is inspect.Parameter.KEYWORD_ONLY
    assert params["unclaimed_s"].default is inspect.Parameter.empty


def test_a_grant_forms_the_name_and_stores_the_row():
    grant_id = grant()
    assert re.fullmatch(r"[0-9a-f]{32}", grant_id)
    got = rows()
    assert len(got) == 1
    row = got[0]
    assert row["id"] == grant_id
    assert row["name"] == "builder-subconscious@acme"
    assert row["recipient"] == "builder@acme"
    assert row["word"] == "subconscious"
    assert row["launch"] == "launch-1"
    assert (row["claimed"], row["revoked"]) == (0, 0)
    assert row["credential_hash"] is None and row["claim_pid"] is None
    assert row["claimed_at"] is None and row["revoked_at"] is None
    assert row["unclaimed_s"] == 30
    assert STAMP.match(row["granted_at"])


@pytest.mark.parametrize("recipient, word, name, stored", [
    ("fleet-lead", "subconscious", "fleet-lead-subconscious", "fleet-lead"),
    ("builder@global", "subconscious", "builder-subconscious", "builder"),
    ("agent-3@acme", "subconscious", "agent-3-subconscious", "agent-3"),
])
def test_the_name_follows_the_parents_scope(recipient, word, name, stored):
    grant(recipient, word)
    row = rows()[0]
    assert (row["name"], row["recipient"]) == (name, stored)


def test_two_parents_may_be_granted_the_same_word():
    grant("builder@acme", launch="one")
    grant("other@acme", launch="two")
    assert {r["name"] for r in rows()} == {"builder-subconscious@acme",
                                           "other-subconscious@acme"}


@pytest.mark.parametrize("recipient, word, launch, bound", [
    ("", "subconscious", "L", 1),
    ("a b", "subconscious", "L", 1),
    ("builder@acme", "Subconscious", "L", 1),
    ("builder@acme", "sub-conscious", "L", 1),
    ("builder@acme", "", "L", 1),
    ("builder@acme", "subconscious", "", 1),
    ("builder@acme", "subconscious", "   ", 1),
    ("builder@acme", "subconscious", "L", -1),
    ("builder@acme", "subconscious", "L", True),
    ("builder@acme", "subconscious", "L", float("nan")),
])
def test_a_bad_argument_is_refused_and_writes_nothing(recipient, word, launch, bound):
    with pytest.raises(ValueError):
        api.grant_sender(recipient, word, launch, unclaimed_s=bound)
    assert not store.path().exists()


def test_a_missing_bound_is_refused():
    with pytest.raises(TypeError):
        api.grant_sender("builder@acme", "subconscious", "L")


# --------------------------------------------------------------------------- conflicts

def test_a_live_binding_holds_the_name():
    hold_binding("builder-subconscious@acme")
    with pytest.raises(api.GrantConflict) as caught:
        grant()
    assert caught.value.code == api.GRANT_CONFLICT == "grant-conflict"
    assert caught.value.holders == ("binding",)
    assert "a live session holds builder-subconscious@acme" in str(caught.value)
    assert rows() == []


def test_a_released_binding_does_not_hold_the_name():
    hold_binding("builder-subconscious@acme", released=True)
    assert grant()


def test_a_send_only_name_holds_it():
    hold_send_only("builder-subconscious@acme")
    with pytest.raises(api.GrantConflict) as caught:
        grant()
    assert caught.value.holders == ("send-only",)
    assert "builder-subconscious@acme is a send-only name" in str(caught.value)
    assert rows() == []


def test_a_freed_send_only_name_does_not_hold_it():
    hold_send_only("builder-subconscious@acme", freed=True)
    assert grant()


def test_a_declared_scoped_word_holds_the_word():
    declare_word()
    with pytest.raises(api.GrantConflict) as caught:
        grant()
    assert caught.value.holders == ("scoped-word",)
    assert "the word subconscious is a scoped word turns declares" in str(caught.value)
    assert rows() == []


def test_a_freed_scoped_word_does_not_hold_the_word():
    declare_word(freed=True)
    assert grant()


def test_an_unrevoked_grant_holds_the_name():
    grant(launch="first")
    with pytest.raises(api.GrantConflict) as caught:
        grant(launch="second")
    assert caught.value.holders == ("grant",)
    assert "an unrevoked grant holds builder-subconscious@acme" in str(caught.value)
    assert len(rows()) == 1


def test_a_revoked_grant_frees_the_name_for_another():
    first = grant(launch="first")
    write("UPDATE grants SET revoked = 1, revoked_at = '2026-01-01T00:00:00Z' "
          "WHERE id = ?", (first,))
    second = grant(launch="second")
    assert second != first
    assert [r["id"] for r in rows() if r["revoked"] == 0] == [second]


def test_a_conflict_names_every_holder():
    declare_word()
    hold_binding("builder-subconscious@acme")
    with pytest.raises(api.GrantConflict) as caught:
        grant()
    assert caught.value.holders == ("scoped-word", "binding")
    assert "scoped word" in str(caught.value)
    assert "live session" in str(caught.value)


def test_a_parent_that_is_bound_does_not_hold_the_formed_name():
    hold_binding("builder@acme")
    grant_id = grant()
    assert [r["id"] for r in rows()] == [grant_id]


# --------------------------------------------------------------------------- the store

def test_a_claim_without_its_hash_is_refused_by_the_store():
    grant_id = grant()
    with pytest.raises(sqlite3.IntegrityError):
        write("UPDATE grants SET claimed = 1 WHERE id = ?", (grant_id,))


def test_two_unrevoked_rows_cannot_share_a_name():
    grant()
    with pytest.raises(sqlite3.IntegrityError):
        write("INSERT INTO grants(id, name, recipient, word, launch, granted_at, "
              "unclaimed_s) VALUES ('other', 'builder-subconscious@acme', "
              "'builder@acme', 'subconscious', 'launch-2', '2026-01-01T00:00:00Z', 1)")


def test_a_version_six_store_gains_the_grant_tables_at_its_next_open():
    target = store.path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target)
    try:
        for step in schema_mod.STEPS[:6]:
            conn.executescript(step)
        conn.execute("PRAGMA user_version = 6")
        conn.commit()
    finally:
        conn.close()
    conn = open_write()
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 13
        assert [r[1] for r in conn.execute("PRAGMA table_info(grants)")] == [
            "id", "name", "recipient", "word", "launch", "claimed", "revoked",
            "credential_hash", "claim_pid", "claim_started", "granted_at", "claimed_at",
            "revoked_at", "unclaimed_s"]
        assert [r[1] for r in conn.execute("PRAGMA table_info(grant_posts)")] == [
            "message_id", "grant_id", "invocation", "kind"]
        assert "grants" in schema_mod.TABLES and "grant_posts" in schema_mod.TABLES
    finally:
        conn.close()


# --------------------------------------------------------------------------- the hold

def test_no_session_binds_a_granted_name_and_nobody_mails_it(rig):
    grant()
    with pytest.raises(DaemonError) as caught:
        bind(name="builder-subconscious", scope="acme")
    assert caught.value.code == wire.NAME_RESERVED
    assert "builder-subconscious@acme is a granted sender for builder@acme" in str(
        caught.value)
    assert "no session binds it" in str(caught.value)
    assert "builder-subconscious@acme" not in rig.daemon.bindings
    assert rig.daemon.resolve("builder-subconscious@acme").send_only


def test_no_program_registers_a_granted_name():
    grant("fleet-lead")
    with pytest.raises(reserved.Refused) as caught:
        reserved.register("fleet-lead-subconscious", chain=object())
    assert "fleet-lead-subconscious is a granted sender for fleet-lead" in str(
        caught.value)
    assert "no program registers it" in str(caught.value)


def test_a_revoked_grant_lets_the_name_bind(rig):
    grant_id = grant()
    write("UPDATE grants SET revoked = 1, revoked_at = '2026-01-01T00:00:00Z' "
          "WHERE id = ?", (grant_id,))
    assert not rig.daemon.resolve("builder-subconscious@acme").send_only
    got = bind(name="builder-subconscious", scope="acme")
    assert got["identity"]["qualified"] == "builder-subconscious@acme"


# --------------------------------------------------------------------------- the claim

def test_claim_takes_the_grant_id():
    params = inspect.signature(api.claim).parameters
    assert list(params) == ["grant_id"]


def _stored_text() -> bytes:
    blob = store.path().read_bytes()
    wal = Path(str(store.path()) + "-wal")
    if wal.exists():
        blob += wal.read_bytes()
    return blob


def test_the_first_claim_returns_the_credential_once():
    grant_id = grant()
    got = api.claim(grant_id)
    assert (got.grant_id, got.name, got.recipient) == (
        grant_id, "builder-subconscious@acme", "builder@acme")
    assert got.credential not in repr(got) and got.credential not in str(got)
    row = rows()[0]
    assert row["credential_hash"] == hashlib.sha256(got.credential.encode()).hexdigest()
    assert got.credential.encode() not in _stored_text()
    assert (row["claimed"], row["revoked"], row["claim_pid"]) == (1, 0, os.getpid())
    st = DEFAULT_PROC.stat(os.getpid())
    assert row["claim_started"] == (None if st is None else st[1])
    assert STAMP.match(row["claimed_at"])
    with pytest.raises(api.GrantRefused) as caught:
        api.claim(grant_id)
    assert caught.value.code == api.GRANT_REFUSED == "grant-refused"
    assert "already claimed" in str(caught.value)
    assert got.credential not in str(caught.value)
    assert rows()[0]["credential_hash"] == row["credential_hash"]


def test_the_credential_is_not_logged(caplog):
    with caplog.at_level(logging.DEBUG, logger="comms.grants"):
        got = api.claim(grant())
    assert got.credential not in caplog.text


def test_a_grant_id_that_is_not_one_is_refused_and_writes_nothing():
    with pytest.raises(ValueError):
        api.claim(None)
    with pytest.raises(api.GrantRefused, match="no such grant"):
        api.claim("")
    assert not store.path().exists()


def test_an_unknown_grant_is_refused():
    grant()
    with pytest.raises(api.GrantRefused, match="no such grant") as caught:
        api.claim("missing")
    assert caught.value.code == "grant-refused"
    assert len(rows()) == 1


def test_a_revoked_grant_cannot_be_claimed():
    grant_id = grant()
    write("UPDATE grants SET revoked = 1, revoked_at = '2026-01-01T00:00:00Z' "
          "WHERE id = ?", (grant_id,))
    with pytest.raises(api.GrantRefused, match="is revoked"):
        api.claim(grant_id)
    assert rows()[0]["claimed"] == 0 and rows()[0]["credential_hash"] is None


def test_a_grant_unclaimed_past_its_bound_is_revoked_and_frees_the_name():
    grant_id = grant(unclaimed_s=30)
    write("UPDATE grants SET granted_at = '2020-01-01T00:00:00Z' WHERE id = ?",
          (grant_id,))
    with pytest.raises(api.GrantRefused, match="unclaimed past its bound") as caught:
        api.claim(grant_id)
    assert caught.value.code == "grant-refused"
    row = rows()[0]
    assert (row["revoked"], row["claimed"], row["credential_hash"]) == (1, 0, None)
    assert STAMP.match(row["revoked_at"])
    assert grant(launch="later") != grant_id


def test_a_grant_at_exactly_its_bound_can_still_be_claimed():
    grant_id = grant(unclaimed_s=10)
    write("UPDATE grants SET granted_at = ? WHERE id = ?", (stamp(1000), grant_id))
    got = grants.claim(grant_id, clock=lambda: 1010)
    assert got.grant_id == grant_id and got.credential
    assert rows()[0]["claimed"] == 1


def test_a_grant_just_past_its_bound_is_revoked():
    grant_id = grant(unclaimed_s=10)
    write("UPDATE grants SET granted_at = ? WHERE id = ?", (stamp(1000), grant_id))
    with pytest.raises(api.GrantRefused, match="unclaimed past its bound"):
        grants.claim(grant_id, clock=lambda: 1010.001)
    assert rows()[0]["revoked"] == 1 and rows()[0]["claimed"] == 0


def test_a_claim_records_the_process_view_it_is_given():
    class View:
        def stat(self, pid):
            assert pid == os.getpid()
            return (1, "start-token")

    grants.claim(grant(), proc=View())
    assert rows()[0]["claim_started"] == "start-token"
    assert rows()[0]["claim_pid"] == os.getpid()


def test_a_process_view_that_cannot_be_read_still_claims():
    class View:
        def stat(self, pid):
            raise OSError("unread")

    got = grants.claim(grant(), proc=View())
    assert got.credential
    assert rows()[0]["claim_pid"] == os.getpid()
    assert rows()[0]["claim_started"] is None
    assert got.credential.encode() not in _stored_text()
