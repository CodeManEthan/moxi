"""`GET /api/refused?day=` over a seeded call log: each refused request counted once, the
door's own check not at all."""

from __future__ import annotations

import pytest
from uipage_kit import SECRETS, get, get_raw, log_rows, noon, seed_grants

from moxi import times
from moxi_connector import calllog, grants, uipage, uipagedigest, uipagehandlers

URL = "https://door.example.com"


@pytest.fixture
def at():
    return noon(2)


@pytest.fixture(autouse=True)
def seams(monkeypatch, config_file):
    monkeypatch.setattr(uipagehandlers, "tunnel_read", lambda: uipagehandlers.NONE)
    monkeypatch.setattr(uipagehandlers, "_logged", set())
    monkeypatch.setattr(uipagedigest, "_shared", None)
    config_file(f'public_url = "{URL}"\n')
    seed_grants()


def stranger(t: float, route: str = "mcp", status: int = 401, **extra) -> dict:
    return {"at": t, "kind": "request", "request": "r", "method": "POST", "route": route,
            "status": status, "grant": None, "client": None, **extra}


def summary(t: float, name: str, count: int, per: str = "minute") -> dict:
    return {"at": t + 60, "kind": "summary", "class": name, "count": count, "per": per,
            "since": calllog.stamp(t)}


def refused(day: str | None = None) -> dict:
    got = get("/api/refused", day=times.day(noon(2)) if day is None else day)
    assert got["state"] == "up", got
    return got


def test_an_empty_day_counts_nothing():
    got = refused()
    assert set(got) == set(uipage.REFUSED)
    assert got["kinds"] == {"no-sign-in": 0, "bad-sign-in": 0, "turned-away": 0, "slowed": 0}
    assert (got["ended_calls"], got["busiest"], got["codes"], got["burns"], got["callbacks"],
            got["earlier"]) == (0, None, [], [], [], [])


def test_each_kind_counts_its_classes(at):
    log_rows(stranger(at), stranger(at + 1),
             stranger(at + 2, "authorize", 400), stranger(at + 3, "token", 401),
             stranger(at + 4, "token", 421), stranger(at + 5, "authorize", 429),
             stranger(at + 6, "register", 400), stranger(at + 7, "register", 421),
             stranger(at + 8, "register", 429), stranger(at + 9, "mcp", 429))
    assert refused()["kinds"] == {"no-sign-in": 2, "bad-sign-in": 2, "turned-away": 1,
                                  "slowed": 3}


@pytest.mark.parametrize(("route", "status", "extra"), [
    ("other", 404, {}), ("mcp", 421, {}), ("mcp", 405, {}),
    ("revoke", 400, {}), ("prm", 200, {}), ("asm", 200, {}),
    ("token", 500, {}), ("mcp", 503, {}),
    ("mcp", 401, {"refused_why": "expired"}),
], ids=["other-404", "mcp-421", "mcp-405", "revoke-400", "prm", "asm", "token-500",
        "mcp-503", "expired"])
def test_what_is_no_try_at_a_sign_in_or_a_call_is_left_out(at, route, status, extra):
    log_rows(stranger(at, route, status, **extra))
    got = refused()
    assert not any(got["kinds"].values()) and got["ended_calls"] == 0


def test_calls_from_sign_ins_that_are_over_are_their_own_count(at):
    log_rows(stranger(at, refused_why="ended"), stranger(at + 1, refused_why="revoked"),
             stranger(at + 2, refused_why="stale"), stranger(at + 3, refused_why="expired"),
             summary(at, "mcp-401-revoked", 5))
    got = refused()
    assert got["ended_calls"] == 8
    assert got["kinds"]["no-sign-in"] == 0


def test_summaries_add_their_count_once_by_their_since(at):
    log_rows(*(stranger(at + i) for i in range(10)), summary(at, "mcp-401", 25),
             summary(at, "mcp-401", 100, per="hour"),
             summary(at - 86_400, "mcp-401", 7))           # another day's
    assert refused()["kinds"]["no-sign-in"] == 135


def test_the_doors_own_check_is_not_counted(at):
    log_rows(stranger(at), stranger(at + 1),
             {"at": at + 2, "kind": "check", "url": URL + "/mcp", "passed": True,
              "unsigned_status": 401},
             {"at": at + 3, "kind": "check", "url": URL + "/mcp", "passed": False,
              "unsigned_status": 200})
    assert refused()["kinds"]["no-sign-in"] == 1


def test_wrong_codes_are_by_client_and_not_bad_sign_ins(at):
    client = SECRETS["client"]
    log_rows(stranger(at, "authorize", 400), stranger(at + 1, "authorize", 400),
             stranger(at + 2, "token", 400),
             {"at": at, "kind": "code-miss", "client": client, "tries": 4},
             {"at": at + 1, "kind": "code-miss", "client": client, "tries": 3},
             {"at": at + 5, "kind": "code-miss", "client": "unknown-client", "tries": 4})
    got = refused()
    assert got["kinds"]["bad-sign-in"] == 0
    first, second = got["codes"]
    assert (first["client_name"], first["registered"], first["signed_in"],
            first["misses"]) == (None, None, False, 1)
    assert (second["client_name"], second["signed_in"], second["misses"]) == (
        "Claude", True, 2)
    assert second["registered"] is not None
    assert (second["first"], second["last"]) == pytest.approx((at, at + 1))


def test_the_busiest_minute_is_from_ten_up(at):
    log_rows(*(stranger(at + i) for i in range(9)))
    assert refused()["busiest"] is None
    log_rows(stranger(at + 9), stranger(at + 3600))
    uipagedigest._shared = None
    busiest = refused()["busiest"]
    assert busiest == {"at": pytest.approx((at // 60) * 60), "count": 10}
    log_rows(summary(at + 7200, "mcp-401", 30))
    assert refused()["busiest"]["count"] == 30


def test_burns_that_dropped_codes_are_listed_newest_first_for_the_requested_day(at):
    log_rows({"at": at + 2, "kind": "code-burned", "dropped": [None]},
             {"at": at, "kind": "code-burned", "dropped": ["desk"]},
             {"at": at + 3, "kind": "code-burned", "dropped": []},
             {"at": at + 4, "kind": "code-burned"},
             {"at": noon(1), "kind": "code-burned", "dropped": ["phone"]})
    assert refused(times.day(at))["burns"] == [
        {"at": at + 2, "dropped": [None]},
        {"at": at, "dropped": ["desk"]},
    ]


def test_callbacks_are_one_per_pair_newest_first_five_at_most(at):
    def register(t, name, *dropped, kept=0):
        return {"at": t, "kind": "register", "client": None, "client_name": name,
                "auth_method": "none", "kept": kept, "dropped": list(dropped)}

    log_rows(register(at, "Alpha", "https://a.example/cb"),
             register(at + 1, "Alpha", "https://a.example/cb"),
             register(at + 2, "Beta", "https://b.example/cb", "https://b2.example/cb"),
             register(at + 3, "Gamma", "https://g.example/cb", kept=1),
             register(at + 4, "Delta"),
             register(at + 5, "Eps", "https://e.example/cb"),
             register(at + 6, None, "https://n.example/cb"),
             register(at + 7, "Zeta", "https://z.example/cb"))
    got = refused()["callbacks"]
    assert [(c["client_name"], c["app_address"]) for c in got] == [
        ("Zeta", "https://z.example/cb"), (None, "https://n.example/cb"),
        ("Eps", "https://e.example/cb"), ("Beta", "https://b.example/cb"),
        ("Beta", "https://b2.example/cb")]
    assert got[0]["at"] == pytest.approx(at + 7)


def test_earlier_lists_the_days_before_that_hold_a_refusal():
    log_rows(stranger(noon(1)), stranger(noon(3), refused_why="expired"),
             {"at": noon(4), "kind": "code-burned", "misses": 20, "dropped": []},
             stranger(noon(5), refused_why="ended"))
    got = refused(times.day(noon(0)))
    assert got["earlier"] == [times.day(noon(1)), times.day(noon(4)), times.day(noon(5))]


def test_a_day_that_isnt_a_date_is_refused():
    assert get_raw("/api/refused", day="12/01/2026")[0] == 400


def test_an_unreadable_grants_file_is_an_error():
    grants.grants_path().write_bytes(b"[]")
    got = get("/api/refused", day=times.day(noon(2)))
    assert (got["state"], got["detail"]) == ("error", uipagehandlers.GRANTS_UNREADABLE)
    assert got["kinds"] is None and got["codes"] == [] and got["burns"] == []


def test_a_failure_names_only_its_class(monkeypatch):
    def boom(day):
        raise OSError("/home/someone/calls")

    monkeypatch.setattr(uipagehandlers, "read_refused", boom)
    got = get("/api/refused")
    assert got["state"] == "error" and "OSError" in got["detail"]
    assert got["burns"] == []
    assert "someone" not in got["detail"]


def test_classes_read_as_route_status_and_why():
    assert uipagehandlers.parse_class("mcp-401-ended") == ("mcp", 401, "ended")
    assert uipagehandlers.parse_class("token-400") == ("token", 400, None)
    assert uipagehandlers.parse_class("register") == ("register", None, None)
