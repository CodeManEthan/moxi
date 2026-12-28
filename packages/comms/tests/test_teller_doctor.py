"""The teller's rows in `moxi doctor`: one `told: <module>` row per record file, read
from the record alone."""

from __future__ import annotations

import pytest

from moxi_comms import checks, teller
from moxi_comms.sending import Recipient, Refusal, SendResult

from conftest import FakeClock

MODULE = "usage"


@pytest.fixture
def clock(monkeypatch):
    now = FakeClock()
    monkeypatch.setattr(teller, "_clock", now)
    monkeypatch.setattr(teller, "_sleep", now.advance)
    return now


def answer(word):
    def fake(module, name, to, text, *, expires, interrupt):
        if word == "sent":
            return SendResult("sent", message_id="m", recipients=tuple(
                Recipient(n, "live") for n in to))
        outcome, _, code = word.partition(":")
        return SendResult(outcome, refusal=Refusal(code or outcome, f"{word} said"))
    return fake


def tell(monkeypatch, word, key, *, sender="usage", **kw):
    monkeypatch.setattr(teller, "_send_as", answer(word))
    return teller.tell(MODULE, sender, key, "lead", "hi", **kw)


def row(module=MODULE, *, restart=lambda: "restart comms' daemon"):
    found = [r for r in teller.doctor_rows(restart=restart)
             if r.name == f"told: {module}"]
    assert len(found) == 1
    return found[0]


def test_no_record_no_row():
    assert teller.doctor_rows() == []


def test_everything_posted_is_ok(clock, monkeypatch):
    tell(monkeypatch, "sent", ("a",))
    tell(monkeypatch, "sent", ("b",))
    assert row()[2:4] == ("ok", "2 told in 24 h, all posted")
    clock.advance(25 * 3600)
    assert row()[2:4] == ("ok", "nothing told in 24 h")


def test_a_send_waiting_on_comms_says_why_and_how_to_fix_it(clock, monkeypatch):
    tell(monkeypatch, "offline", ("a",))
    tell(monkeypatch, "cache-unread", ("b",))
    tell(monkeypatch, "refused:name-reserved", ("c",), retry_reserved=True)
    found = row()
    assert found.state == "warn"
    assert "1 send(s) waiting since" in found.detail
    for reason in ("(offline)", "(cache-unread)", "(name-reserved)"):
        assert reason in found.detail
    assert found.problem == "Messages are waiting"
    assert found.fix_words == (
        "Check the cache rows in the doctor report for the recipient's cache error. "
        "Run usage outside an agent session so it can retry. "
        "Restart comms' daemon")
    assert found.fix == found.fix_words
    assert found.fix_command is None


def test_a_tell_stopped_before_its_first_try_waits_for_its_next_call(clock):
    with teller._held(MODULE) as rec:
        rec.write(("a",), teller._mark([]), teller._new_line(
            "key", ("a",), name="usage", text="hi", named=["lead"], bound_s=3600.0,
            keep_days=30, fields={}))
    assert row().state == "ok"                       # younger than SENDING_S: in hand
    clock.advance(teller.SENDING_S + 1)
    found = row()
    assert found.state == "warn" and "(no-try)" in found.detail
    assert found.problem == "Messages are waiting"
    assert found.fix_words == "Wait for usage's next call to resume sending"
    assert found.fix_command is None


def test_a_send_past_its_bound_no_call_ended_is_lapsed(clock, monkeypatch):
    tell(monkeypatch, "offline", ("a",))
    clock.advance(3600 + 1)
    found = row()
    assert found.state == "warn"
    assert "usage has not tried again since" in found.detail
    assert found.problem == "The module let sends pass their deadline"
    assert found.fix == "Check that usage's timer or service runs" == found.fix_words
    assert found.fix_command is None


def test_sends_ended_without_a_post_are_counted_with_their_fix(clock, monkeypatch):
    tell(monkeypatch, "refused:credential", ("a",))
    tell(monkeypatch, "refused:not-reserved", ("b",))
    tell(monkeypatch, "offline", ("c",), hold_s=30.0, bound_s=30.0)
    found = row()
    assert found.state == "warn"
    assert "3 ended without a post in 24 h: 2 refused, 1 unsent" in found.detail
    assert "codes: 1 credential, 1 not-reserved, 1 offline" in found.detail
    assert found.problem == "Sends ended with no post recorded"
    assert found.fix_words == ("Renew the token for usage. Check the reservation for "
                               "usage and reinstall usage if the reservation is missing")
    assert found.fix_command == "moxi comms reserved renew usage"
    assert found.fix == f"{found.fix_words}. Run: {found.fix_command}"
    clock.advance(25 * 3600)
    assert row().state == "ok"


def test_a_credential_end_alone_gives_its_renew_command(clock, monkeypatch):
    tell(monkeypatch, "refused:credential", ("a",))
    found = row()
    assert found.state == "warn"
    assert found.fix_words == "Renew the token for usage"
    assert found.fix_command == "moxi comms reserved renew usage"
    assert found.fix == "Renew the token for usage. Run: moxi comms reserved renew usage"


def test_two_credential_ends_keep_both_sender_commands(clock, monkeypatch):
    tell(monkeypatch, "refused:credential", ("a",), sender="meter")
    tell(monkeypatch, "refused:credential", ("b",), sender="usage")
    found = row()
    assert found.fix_command == "moxi comms reserved renew meter"
    assert found.fix_words == ("Renew the token for meter. Renew the token for usage "
                               "by running moxi comms reserved renew usage")


def test_waiting_lapsed_and_ended_sends_keep_their_problem_and_commands(clock, monkeypatch):
    monkeypatch.setattr(checks, "restart_parts", lambda: (
        "Restart Comms' delivery daemon", ["moxi", "services", "restart", "comms/daemon"]))
    tell(monkeypatch, "offline", ("a",))
    clock.advance(3601)
    tell(monkeypatch, "offline", ("b",))
    tell(monkeypatch, "refused:credential", ("c",))
    found = row(restart=None)
    assert found.problem == ("Messages are waiting, the module let sends pass their "
                             "deadline and sends ended with no post recorded")
    assert found.fix_command == "moxi services restart comms/daemon"
    assert found.fix_words == ("Restart Comms' delivery daemon. Check that usage's "
                               "timer or service runs. Renew the token for usage by "
                               "running moxi comms reserved renew usage")


def test_an_ended_send_without_specific_remedy_points_to_the_details(clock, monkeypatch):
    tell(monkeypatch, "refused:other", ("a",))
    found = row()
    assert found.state == "warn"
    assert found.fix_words == "Review the send details"
    assert found.fix_command is None


def test_a_record_that_cannot_be_read_fails(clock):
    teller.record_path("broken").mkdir(parents=True)
    found = row("broken")
    assert found.state == "fail" and str(teller.record_path("broken")) in found.detail
    assert found.problem == "Comms could not read a module's record of told messages"
    assert found.fix_words == (f"Check that {teller.record_path('broken')} is "
                               "readable by this account")
    assert found.fix_command is None


def test_comms_doctor_carries_the_told_rows(clock, monkeypatch):
    tell(monkeypatch, "sent", ("a",))
    assert [r.name for r in checks.doctor_rows() if r.name.startswith("told: ")] == [
        "told: usage"]
