"""`GET /api/signins` over a seeded state folder, and the strict read of the grants file."""

from __future__ import annotations

import time

import pytest
from uipage_kit import SECRETS, get, seed_grants

from moxi_connector import facilitate, grants, uipage, uipagehandlers

URL = "https://door.example.com"


@pytest.fixture(autouse=True)
def no_tunnel(monkeypatch):
    """tunnel holds no entry unless a test says otherwise."""
    monkeypatch.setattr(uipagehandlers, "tunnel_read", lambda: uipagehandlers.NONE)
    monkeypatch.setattr(uipagehandlers, "_logged", set())


def by_id(rows):
    return {row["id"]: row for row in rows}


def test_sign_ins_and_keys_are_listed_with_app_and_identity(config_file):
    config_file(f'public_url = "{URL}"\n')
    seed_grants()
    got = get("/api/signins")
    assert (got["state"], got["detail"]) == ("up", None) and len(got["today"]) == 10
    live = by_id(got["live"])
    assert list(live) == ["1a1b1c1d", "0a0b0c0d"] and got["ended"] == []
    assert set(live["0a0b0c0d"]) == set(uipage.SIGNIN_KEYS)
    signin, key = live["0a0b0c0d"], live["1a1b1c1d"]
    assert (signin["kind"], signin["app"], signin["identity"], signin["label"],
            signin["client_name"]) == ("sign-in", "claude", None, "desk", "Claude")
    assert (key["kind"], key["app"], key["identity"], key["label"]) == (
        "key", None, "muse", None)
    assert signin["stale"] is False and key["stale"] is False
    assert signin["used"] is not None and key["used"] is None
    assert signin["revoked"] is None and signin["revoked_by"] is None
    assert not signin["facilitate"] and not key["facilitate"]


def test_an_ended_sign_in_says_when_and_by_what(config_file):
    config_file(f'public_url = "{URL}"\n')
    now = time.time()
    seed_grants()
    store = grants.Store()
    store.revoke("0a0b0c0d", by="refresh-reuse")
    data = store.view()
    old = dict(data["grants"]["1a1b1c1d"], refreshed=now - 40 * grants.DAY,
               made=now - 40 * grants.DAY)
    seed_grants(grants={"0a0b0c0d": data["grants"]["0a0b0c0d"], "1a1b1c1d": old},
                clients=data["clients"])
    got = get("/api/signins")
    assert got["live"] == []
    ended = by_id(got["ended"])
    assert ended["0a0b0c0d"]["state"] == "revoked"
    assert ended["0a0b0c0d"]["revoked_by"] == "refresh-reuse"
    assert ended["0a0b0c0d"]["revoked"] >= now - 5
    assert ended["1a1b1c1d"]["state"] == "expired" and ended["1a1b1c1d"]["revoked"] is None


def test_a_sign_in_made_under_another_address_is_stale(config_file):
    config_file('public_url = "https://other.example.com"\n')
    seed_grants()
    got = get("/api/signins")
    assert all(row["stale"] for row in got["live"])


def test_stale_is_null_while_the_address_set_now_cant_be_read(config_file, monkeypatch):
    config_file("")
    monkeypatch.setattr(uipagehandlers, "tunnel_read", lambda: uipagehandlers.UNREADABLE)
    seed_grants()
    got = get("/api/signins")
    assert got["state"] == "up" and [row["stale"] for row in got["live"]] == [None, None]


def test_facilitate_is_the_switch_files_and_false_while_withheld(config_file):
    config_file(f'public_url = "{URL}"\n')
    seed_grants()
    path = facilitate.facilitate_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(facilitate.dump({"0a0b0c0d"}))
    got = by_id(get("/api/signins")["live"])
    assert got["0a0b0c0d"]["facilitate"] and not got["1a1b1c1d"]["facilitate"]
    config_file(f'public_url = "{URL}"\n[tools]\nwithheld = ["facilitate"]\n')
    got = by_id(get("/api/signins")["live"])
    assert not got["0a0b0c0d"]["facilitate"]


def test_no_file_is_nobody_signed_in(config_file):
    config_file("")
    assert get("/api/signins") | {"today": None} == {
        "state": "up", "detail": None, "today": None, "live": [], "ended": []}


@pytest.mark.parametrize("text", [
    "not json",
    '{"clients": {}}',
    '{"clients": {}, "grants": []}',
    '{"version": 1, "clients": {}, "grants": {"0a0b0c0d": {"made": 1}}}',
    '[1, 2]',
])
def test_a_file_that_cant_be_read_is_an_error_never_empty(config_file, text):
    config_file("")
    path = grants.grants_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    got = get("/api/signins")
    assert (got["state"], got["detail"]) == ("error", uipagehandlers.GRANTS_UNREADABLE)
    assert got["live"] == got["ended"] == []


def test_a_grants_path_that_isnt_a_file_is_an_error(config_file):
    config_file("")
    grants.grants_path().mkdir(parents=True)
    got = get("/api/signins")
    assert (got["state"], got["detail"]) == ("error", uipagehandlers.GRANTS_UNREADABLE)


def test_the_strict_read_raises_where_the_store_reads_empty():
    path = grants.grants_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{")
    assert grants.Store().view()["grants"] == {}
    with pytest.raises(uipagehandlers.Unreadable):
        uipagehandlers.read_grants()


def test_settings_that_cant_be_read_are_an_error(config_file):
    config_file("port = \"not a port\"\n")
    seed_grants()
    got = get("/api/signins")
    assert (got["state"], got["detail"]) == ("error", uipagehandlers.SETTINGS_UNREADABLE)


def test_a_row_holds_no_client_id_or_hash(config_file):
    config_file(f'public_url = "{URL}"\n')
    seed_grants()
    got = get("/api/signins")
    text = repr(got)
    assert not any(value in text for value in SECRETS.values())
