"""The teller's dry run, through comms' own check path, and a record's words
(`Told.lines()`)."""

from __future__ import annotations

import pytest

from moxi_comms import sending, teller
from moxi_dev.testing import time_settings
from moxi_comms.client import DaemonOffline
from moxi_comms.sending import Recipient, Refusal, SendResult

from conftest import FakeClock

MODULE = "usage"
KEY = ("acme", "limit", "5h")


@pytest.fixture
def clock(monkeypatch):
    now = FakeClock(1_800_000_000.0)
    monkeypatch.setattr(teller, "_clock", now)
    monkeypatch.setattr(teller, "_sleep", now.advance)
    return now


@pytest.fixture
def checks(monkeypatch):
    """comms' reserved-send path, answering each check by recipient; records each call's
    `check` flag."""
    seen = []

    def run_reserved(ctx, args, *, module, name, tags):
        seen.append((module, name, tuple(tags), args.check))
        if "stranger" in tags:
            return SendResult("refused", refusal=Refusal("unknown-recipient",
                                                         "no one is named stranger"))
        return SendResult("would-send",
                          recipients=tuple(Recipient(t, "live") for t in tags))

    monkeypatch.setattr(sending, "run_reserved", run_reserved)
    return seen


def test_a_dry_run_checks_each_send_and_records_nothing(clock, checks, monkeypatch):
    def no_send(*_a, **_k):
        raise AssertionError("a dry run sent")

    monkeypatch.setattr(teller, "_send_as", no_send)
    told = teller.tell(MODULE, "usage", KEY, ["lead", "stranger"], "near the limit",
                       split=True, dry_run=True)
    assert checks == [(MODULE, "usage", ("lead",), True),
                      (MODULE, "usage", ("stranger",), True)]
    assert told.state == "would-send"
    assert [s.state for s in told.sends] == ["would-send", "refused"]
    assert told.lines() == (
        "would tell acme / limit / 5h under usage (dry run: nothing sent or recorded)",
        "  to lead: would send",
        "  to stranger: refused unknown-recipient: no one is named stranger",
        "  text: near the limit",
    )
    assert not teller.record_path(MODULE).exists()
    assert not teller._lock_path(MODULE).exists()


def test_a_dry_run_says_an_unread_recipients_read(clock, checks, monkeypatch):
    def offline():
        raise DaemonOffline("the daemon is not running")

    monkeypatch.setattr(teller, "_live_agents", offline)
    told = teller.tell(MODULE, "usage", KEY, None, "hi", to_live_agents=True,
                       dry_run=True)
    assert told.lines()[1] == "  to: unread (offline: the daemon is not running)"
    assert checks == []


def test_a_dry_run_of_a_kept_key_is_its_record(clock, monkeypatch):
    time_settings("UTC", "24-hour")
    calls = []

    def fake(module, name, to, text, *, expires, interrupt):
        calls.append(to)
        if to == ["lead"]:
            return SendResult("sent", message_id="m1", recipients=(Recipient("lead",
                                                                             "live"),))
        return SendResult("offline", refusal=Refusal("offline", "daemon down"))

    monkeypatch.setattr(teller, "_send_as", fake)
    teller.tell(MODULE, "usage", KEY, ["lead", "boss"], "hi", split=True)
    told = teller.tell(MODULE, "usage", KEY, ["lead", "boss"], "hi", split=True,
                       dry_run=True)
    assert told.already_told and len(calls) == 2
    assert told.lines() == (
        "already told acme / limit / 5h at 2027-01-15 08:00:00: sent to lead; "
        "trying boss (offline, until 2027-01-15 09:00:00)",)


def test_the_dry_run_goes_through_comms_check_with_no_daemon(clock):
    told = teller.tell(MODULE, "usage", KEY, "lead", "hi", dry_run=True)
    assert told.state == "would-send"
    (send,) = told.sends
    assert send.state != "would-send" and send.code      # refused before any post
    assert not teller.record_path(MODULE).exists()


def test_a_told_records_words(clock, monkeypatch):
    time_settings("UTC", "24-hour")
    monkeypatch.setattr(teller, "_send_as", lambda *a, **k: SendResult(
        "refused", refusal=Refusal("credential", "the token can't be read")))
    told = teller.tell(MODULE, "usage", ("k",), "lead", "hi")
    assert told.lines() == ( "told k at 2027-01-15 08:00:00: refused for lead "
                            "(credential: the token can't be read)",)
    monkeypatch.setattr(teller, "_policy_directors", lambda: ())
    told = teller.tell(MODULE, "usage", ("n",), None, "hi", to_directors=True,
                       why_nobody="no director set")
    assert told.lines() == ("told n at 2027-01-15 08:00:00: nobody: no director set",)
