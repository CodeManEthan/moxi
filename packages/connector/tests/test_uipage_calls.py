"""`GET /api/calls?day=` over a seeded call log: each call once, how it ended, whether a
send went out, and the days before that hold a call."""

from __future__ import annotations

import os

import pytest
from uipage_kit import get, get_raw, log_rows, noon, seed_grants

from moxi import times
from moxi_connector import calllog, uipage, uipagedigest, uipagehandlers

URL = "https://door.example.com"
SIGNIN = "0a0b0c0d"


@pytest.fixture
def at():
    return noon(2)


@pytest.fixture(autouse=True)
def seams(monkeypatch, config_file):
    """No tunnel, nobody on the control socket, a fresh digest, an address set."""
    monkeypatch.setattr(uipagehandlers, "tunnel_read", lambda: uipagehandlers.NONE)
    monkeypatch.setattr(uipagehandlers, "_logged", set())
    monkeypatch.setattr(uipagehandlers, "ask_server",
                        lambda ask=None: (uipagehandlers.NOBODY, None))
    monkeypatch.setattr(uipagedigest, "_shared", None)
    config_file(f'public_url = "{URL}"\n')
    seed_grants()


def request(t: float, rid: str, *, tool: str = "check_messages", provider: str = "comms",
            grant: str | None = SIGNIN, status: int = 200, **extra) -> dict:
    return {"at": t, "kind": "request", "request": rid, "method": "POST", "route": "mcp",
            "rpc": "tools/call", "tool": tool, "provider": provider, "status": status,
            "ms": 41.5, "grant": grant, "client": "c", "user_agent": "ua", **extra}


def send(t: float, rid: str, **extra) -> dict:
    return request(t, rid, tool="send", **extra)


def day_of(t: float) -> str:
    return times.day(t)


def one(row: dict, *more: dict) -> dict:
    t = row["at"]
    log_rows(row, *more)
    got = get("/api/calls", day=day_of(t))
    assert got["state"] == "up", got
    assert len(got["calls"]) == 1, got["calls"]
    return got["calls"][0]

ENDINGS = [
    ("dropped", {"dropped": True}, "hung-up"),
    ("hung-up", {"refusal": "hung-up"}, "hung-up"),
    ("restarting", {"refusal": "restarting"}, "cut"),
    ("tool-error", {"refusal": "tool-error"}, "failed"),
    ("status-500", {"status": 500}, "failed"),
    ("status-400", {"status": 400}, "failed"),
    ("other-refusal", {"refusal": "unknown-tool"}, "refused"),
    ("identity", {"refusal": "identity-unsupported"}, "refused"),
    ("outcome-not-sent", {"outcome": "blocked"}, "refused"),
    ("outcome-sent", {"outcome": "sent"}, "ok"),
    ("plain", {}, "ok"),
    # The first match wins.
    ("dropped-and-restarting", {"dropped": True, "refusal": "restarting"}, "hung-up"),
    ("restarting-and-500", {"refusal": "restarting", "status": 500}, "cut"),
    ("500-and-refusal", {"status": 500, "refusal": "unknown-tool"}, "failed"),
]


@pytest.mark.parametrize(("extra", "want"), [(e, w) for _, e, w in ENDINGS],
                         ids=[name for name, _, _ in ENDINGS])
def test_each_ending(at, extra, want):
    got = one(request(at, "r1", **extra))
    assert got["ending"] == want
    assert got["sent"] is None                   # not a send


def test_a_tool_error_row_fails_its_call_and_is_counted_once(at):
    got = get("/api/calls", day=day_of(at))
    assert got["calls"] == []
    call = one(request(at, "r1"), {"at": at + 0.5, "kind": "tool-error", "request": "r1",
                                  "tool": "check_messages", "provider": "comms",
                                  "error": "Boom", "grant": SIGNIN})
    assert call["ending"] == "failed"


def test_a_tool_error_row_of_another_request_fails_nothing(at):
    call = one(request(at, "r1"), {"at": at + 1, "kind": "tool-error", "request": "r2",
                                  "tool": "x", "provider": "comms", "error": "Boom",
                                  "grant": SIGNIN})
    assert call["ending"] == "ok"


SENT = [
    ("sent", {"outcome": "sent"}, "yes"),
    ("refused", {"outcome": "refused", "refusal": "recipient-unknown"}, "no"),
    ("blocked", {"outcome": "blocked"}, "no"),
    ("offline", {"outcome": "offline"}, "no"),
    ("cache-unread", {"outcome": "cache-unread"}, "no"),
    ("code-alone", {"refusal": "recipient-unknown"}, "no"),
    ("invalid-arguments", {"refusal": "invalid-arguments"}, "no"),
    ("unknown", {"outcome": "unknown"}, "maybe"),
    ("failed", {"outcome": "failed"}, "maybe"),
    ("cut", {"refusal": "restarting"}, "maybe"),
    ("hung-up", {"refusal": "hung-up"}, "maybe"),
    ("dropped", {"dropped": True}, "maybe"),
    ("tool-error", {"refusal": "tool-error"}, "maybe"),
    ("says-nothing", {}, "maybe"),
]


@pytest.mark.parametrize(("extra", "want"), [(e, w) for _, e, w in SENT],
                         ids=[name for name, _, _ in SENT])
@pytest.mark.parametrize("tool", ["send", "send_and_wait"])
def test_whether_a_send_went_out(at, tool, extra, want):
    assert one(request(at, "r1", tool=tool, **extra))["sent"] == want


def test_a_tool_of_another_provider_named_send_is_no_send(at):
    assert one(request(at, "r1", tool="send", provider="other"))["sent"] is None


def test_a_cut_send_may_have_gone_out_and_failed_nothing_else(at):
    call = one(send(at, "r1", refusal="restarting"))
    assert (call["ending"], call["sent"]) == ("cut", "maybe")


def test_a_call_names_its_sign_in_and_carries_only_the_worded_fields(at):
    call = one(request(at, "r1", tool="send", outcome="sent", recipients=["ann", "bo"],
                       message_id="m-1", returned=3, more_waiting=2, cleared="x",
                       waited=30, replied=True, other_unread=1, identity="muse",
                       facilitate="on", refused_why="x"))
    assert set(call) == set(uipage.CALL.items)
    assert (call["grant"], call["label"], call["app"], call["client_name"], call["kind"]) == (
        SIGNIN, "desk", "claude", "Claude", "sign-in")
    assert call["made"] is not None and call["at"] == pytest.approx(at, abs=0.001)
    assert (call["tool"], call["provider"], call["took_ms"]) == ("send", "comms", 41.5)
    assert call["fields"] == {"recipients": ["ann", "bo"], "returned": 3, "more_waiting": 2,
                              "waited": 30.0, "replied": True, "other_unread": 1,
                              "identity": "muse", "facilitate": "on"}
    assert call["refusal"] is None


def test_a_call_under_a_grant_the_file_no_longer_holds_has_no_name(at):
    call = one(request(at, "r1", grant="99999999"))
    assert call["grant"] == "99999999"
    assert [call[k] for k in ("label", "app", "client_name", "kind", "made")] == [None] * 5


def test_a_tools_title_comes_from_the_answering_server(at, monkeypatch):
    monkeypatch.setattr(uipagehandlers, "ask_server", lambda ask=None: (
        uipagehandlers.ANSWERS, {"tools": [
            {"name": "check_messages", "provider": "comms", "title": "Check messages"},
            {"name": "check_messages", "provider": "other", "title": "Not this one"}]}))
    assert one(request(at, "r1"))["title"] == "Check messages"


def test_no_title_while_the_server_doesnt_answer(at):
    assert one(request(at, "r1"))["title"] is None


def test_only_granted_tool_calls_of_the_day_newest_first(at):
    log_rows(request(at, "a"), request(at + 60, "b"), request(at + 120, "c", tool=None),
             request(at + 180, "d", grant=None, status=401),
             {"at": at + 240, "kind": "token", "grant": SIGNIN, "client": "c"},
             request(at + 86_400, "next-day"), request(at - 86_400, "day-before"))
    got = get("/api/calls", day=day_of(at))
    assert got["day"] == day_of(at)
    assert [c["at"] for c in got["calls"]] == pytest.approx([at + 60, at])


def test_today_is_the_day_when_none_is_asked():
    now = noon(0)
    log_rows(request(now, "a"))
    got = get("/api/calls")
    assert got["day"] == got["today"] == day_of(now)
    assert len(got["calls"]) == 1


def test_earlier_lists_the_kept_days_before_that_hold_a_call():
    log_rows(request(noon(1), "a"), request(noon(3), "b"),
             request(noon(4), "c", grant=None, status=401),     # no call of a grant
             request(noon(0), "d"))
    got = get("/api/calls", day=day_of(noon(0)))
    assert got["earlier"] == [day_of(noon(1)), day_of(noon(3))]
    assert get("/api/calls", day=day_of(noon(3)))["earlier"] == []


def test_a_day_whose_first_hours_fall_in_a_pruned_file_is_left_out(monkeypatch):
    import datetime as dt
    from zoneinfo import ZoneInfo

    monkeypatch.setattr(times, "zone", lambda: ZoneInfo("Asia/Kolkata"))
    oldest = uipagehandlers.oldest_kept()
    start = dt.datetime.fromisoformat(oldest).replace(tzinfo=dt.UTC).timestamp()
    # 00:10 UTC is 05:40 in Kolkata: that day began in the file before, which is pruned.
    log_rows(request(start + 600, "a"), request(start + 20 * 3600, "b"))
    later = dt.date.fromisoformat(oldest) + dt.timedelta(days=1)
    got = get("/api/calls", day=(later + dt.timedelta(days=1)).isoformat())
    assert got["earlier"] == [later.isoformat()]


def test_a_day_that_isnt_a_date_is_refused():
    status, body = get_raw("/api/calls", day="2026-13-40")
    assert status == 400 and b"day" in body
    assert get_raw("/api/calls", day="yesterday")[0] == 400


def test_an_unreadable_grants_file_is_an_error(at):
    log_rows(request(at, "a"))
    from moxi_connector import grants

    grants.grants_path().write_bytes(b"{not json")
    got = get("/api/calls", day=day_of(at))
    assert (got["state"], got["detail"], got["calls"]) == (
        "error", uipagehandlers.GRANTS_UNREADABLE, [])


def test_settings_that_cant_be_read_are_an_error(config_file):
    config_file("port = 'x'\n")
    got = get("/api/calls")
    assert got["state"] == "error" and got["detail"] == uipagehandlers.SETTINGS_UNREADABLE


def test_a_failure_names_only_its_class(monkeypatch):
    def boom(day):
        raise RuntimeError("/home/someone/secret")

    monkeypatch.setattr(uipagehandlers, "read_calls", boom)
    got = get("/api/calls")
    assert got["state"] == "error" and "RuntimeError" in got["detail"]
    assert "secret" not in got["detail"]


def test_a_file_replaced_between_the_digest_and_the_read_is_read_again(at):
    log_rows(request(at, "a"))
    assert len(get("/api/calls", day=day_of(at))["calls"]) == 1
    path = calllog.calls_dir() / f"{calllog.day(at)}.jsonl"
    other = path.with_suffix(".tmp")
    other.write_bytes(path.read_bytes())
    path.unlink()
    log_rows(request(at + 1, "b"))
    other.replace(path)
    log_rows(request(at + 2, "c"))
    got = get("/api/calls", day=day_of(at))
    assert [c["at"] for c in got["calls"]] == pytest.approx([at + 2, at])


def test_calls_read_a_replacement_with_the_same_size_and_mtime(at):
    log_rows(request(at, "a", tool="before"))
    assert get("/api/calls", day=day_of(at))["calls"][0]["tool"] == "before"
    path = calllog.calls_dir() / f"{calllog.day(at)}.jsonl"
    stat = path.stat()
    other = path.with_suffix(".tmp")
    other.write_bytes(path.read_bytes().replace(b'"before"', b'"after!"'))
    os.utime(other, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    other.replace(path)
    assert get("/api/calls", day=day_of(at))["calls"][0]["tool"] == "after!"
