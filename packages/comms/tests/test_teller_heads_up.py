"""The teller's heads-up (`tell(..., heads_up=...)`): one line to the heads-up name for
each named recipient that hasn't read an alert, under the alert's key plus
`("heads-up", <name>)`, never with the alert's text, and never to a name that got the
alert itself."""

from __future__ import annotations

import pytest

from moxi_comms import teller
from moxi_comms.sending import Recipient, Refusal, SendResult

from conftest import FakeClock, write_config

MODULE = "rounds"
KEY = ("check-wait", "proj-a", "000000000007", "2026-12-02T10:00:00Z")
ALERT = "proj-a/x B2: its check has waited 2h 05m in this machine's check line"
SUBJECT = "check of proj-a/x B2 waiting"


class Comms:
    """A fake `send_as`: each name's delivery from `deliveries` (`live` otherwise); a
    scripted outcome word first while `script` holds one."""

    def __init__(self, deliveries=None, script=()):
        self.deliveries = dict(deliveries or {})
        self.script = list(script)
        self.calls = []

    def __call__(self, module, name, to, text, *, expires, interrupt):
        self.calls.append((tuple(to), text))
        if self.script:
            word = self.script.pop(0)
            if word != "sent":
                return SendResult(word, refusal=Refusal(word, f"{word} said"))
        return SendResult("sent", message_id=f"m{len(self.calls)}",
                          recipients=tuple(Recipient(n, self.deliveries.get(n, "live"))
                                           for n in to))

    def to(self, name):
        return [text for names, text in self.calls if names == (name,)]


@pytest.fixture
def clock(monkeypatch):
    now = FakeClock()
    monkeypatch.setattr(teller, "_clock", now)
    monkeypatch.setattr(teller, "_sleep", now.advance)
    return now


@pytest.fixture
def comms(monkeypatch):
    fake = Comms()
    monkeypatch.setattr(teller, "_send_as", fake)
    monkeypatch.setattr(teller, "_heads_up_name", lambda: "watcher")
    return fake


def alert(to="lead", **options):
    return teller.tell(MODULE, "rounds", KEY, to, ALERT, heads_up=SUBJECT, **options)


@pytest.mark.parametrize(("delivery", "because"), [
    ("held-cold", "because lead's session is cold."),
    ("unbound", "because no session holds lead."),
    ("waiting", "because lead's session has no endpoint yet."),
])
def test_an_unread_delivery_gets_one_heads_up_under_the_derived_key(clock, comms,
                                                                    delivery, because):
    comms.deliveries = {"lead": delivery}
    told = alert()
    assert told.state == "sent"
    [text] = comms.to("watcher")
    assert text.startswith(f"lead has a rounds alert it hasn't read ({SUBJECT}), sent ")
    assert text.endswith(because)
    [heads_up] = teller.told_records(MODULE, key=KEY + ("heads-up", "lead"))
    assert heads_up.state == "sent" and heads_up.reached == ("watcher",)
    assert heads_up.text == text


def test_the_heads_up_never_holds_the_alerts_text(clock, comms):
    comms.deliveries = {"lead": "held-cold"}
    alert()
    [text] = comms.to("watcher")
    assert ALERT not in text and "2h 05m" not in text


def test_a_live_delivery_gets_none(clock, comms):
    alert()
    assert comms.to("watcher") == []
    assert len(teller.told_records(MODULE)) == 1


def test_no_heads_up_name_set_gives_none(clock, comms, monkeypatch):
    monkeypatch.setattr(teller, "_heads_up_name", lambda: "")
    comms.deliveries = {"lead": "held-cold"}
    alert()
    assert [names for names, _text in comms.calls] == [("lead",)]


def test_the_heads_up_name_being_the_lead_gives_none(clock, comms, monkeypatch):
    monkeypatch.setattr(teller, "_heads_up_name", lambda: "lead")
    comms.deliveries = {"lead": "held-cold"}
    alert()
    assert [names for names, _text in comms.calls] == [("lead",)]


def test_a_heads_up_name_that_got_the_alert_gets_none(clock, comms):
    comms.deliveries = {"lead": "held-cold"}
    alert(to=["lead", "watcher"], split=True)
    assert comms.to("watcher") == [ALERT]


def test_the_queue_owners_copy_counts_as_getting_the_alert(clock, comms, monkeypatch):
    monkeypatch.setattr(teller, "_queue_owner", lambda: "watcher")
    comms.deliveries = {"lead": "held-cold"}
    alert(to_queue_owner=True)
    assert comms.to("watcher") == [ALERT]


def test_only_named_recipients_are_owed_one(clock, comms, monkeypatch):
    monkeypatch.setattr(teller, "_queue_owner", lambda: "owner")
    comms.deliveries = {"owner": "held-cold", "lead": "live"}
    alert(to_queue_owner=True)
    assert comms.to("watcher") == []


def test_each_cold_lead_of_one_alert_gets_its_own(clock, comms):
    comms.deliveries = {"lead": "held-cold", "other": "unbound", "warm": "live"}
    alert(to=["lead", "other", "warm"])
    texts = comms.to("watcher")
    assert [text.split(" ", 1)[0] for text in texts] == ["lead", "other"]


def test_a_tell_again_sends_no_second(clock, comms):
    comms.deliveries = {"lead": "held-cold"}
    alert()
    again = alert()
    assert again.already_told
    assert len(comms.to("watcher")) == 1


def test_no_subject_no_heads_up(clock, comms):
    comms.deliveries = {"lead": "held-cold"}
    teller.tell(MODULE, "rounds", KEY, "lead", ALERT)
    assert comms.to("watcher") == []


def test_a_retried_send_gets_one_heads_up_when_it_posts(clock, comms):
    comms.deliveries = {"lead": "held-cold"}
    comms.script = ["offline"]
    told = alert()
    assert told.state == "trying" and comms.to("watcher") == []
    clock.advance(60)
    retried = teller.retry_told(MODULE)
    assert [one.key for one in retried] == [KEY]
    assert len(comms.to("watcher")) == 1
    clock.advance(60)
    assert teller.retry_told(MODULE) == ()
    assert len(comms.to("watcher")) == 1


def test_a_heads_up_a_pass_died_before_is_sent_by_the_next_retry(clock, comms,
                                                                 monkeypatch):
    comms.deliveries = {"lead": "held-cold"}
    with monkeypatch.context() as died:
        died.setattr(teller, "send_heads_ups", lambda module, key: ())
        alert()
    assert comms.to("watcher") == []
    assert teller.retry_told(MODULE) == ()
    assert len(comms.to("watcher")) == 1


def test_an_alert_past_its_bound_owes_none(clock, comms, monkeypatch):
    comms.deliveries = {"lead": "held-cold"}
    with monkeypatch.context() as died:
        died.setattr(teller, "send_heads_ups", lambda module, key: ())
        alert()
    clock.advance(teller.TELL_BOUND_S + 1)
    teller.retry_told(MODULE)
    assert comms.to("watcher") == []


def test_retry_reads_the_record_alike_however_many_subject_alerts_it_keeps(clock, comms,
                                                                         monkeypatch):
    """Alerts that owe no heads-up cost `retry_told` no record read of their own."""
    comms.deliveries = {"lead": "held-cold"}
    for n in range(12):
        teller.tell(MODULE, "rounds", KEY[:-1] + (f"t{n}",), "lead", ALERT,
                    heads_up=SUBJECT)
    reads = []
    real = teller._read
    monkeypatch.setattr(teller, "_read", lambda *a, **k: reads.append(1) or real(*a, **k))
    teller.retry_told(MODULE)
    keyed = len(reads)
    clock.advance(teller.TELL_BOUND_S + 1)
    reads.clear()
    teller.retry_told(MODULE)
    past = len(reads)
    assert (keyed, past) == (3, 3)
    assert len(comms.to("watcher")) == 12


def test_a_heads_up_retried_runs_no_recheck_and_is_not_returned(clock, comms):
    comms.deliveries = {"lead": "held-cold"}
    comms.script = ["sent", "offline"]
    alert()
    [heads_up] = teller.told_records(MODULE, key=KEY + ("heads-up", "lead"))
    assert heads_up.state == "trying"
    seen = []
    clock.advance(60)
    assert teller.retry_told(MODULE, recheck=lambda told, fields: seen.append(told)) == ()
    assert seen == []
    [heads_up] = teller.told_records(MODULE, key=KEY + ("heads-up", "lead"))
    assert heads_up.state == "sent"


@pytest.mark.parametrize("subject", ["", "  ", "two\nlines", "x" * 201, 3])
def test_a_subject_tell_refuses_writes_nothing(clock, comms, subject):
    with pytest.raises(ValueError):
        teller.tell(MODULE, "rounds", KEY, "lead", ALERT, heads_up=subject)
    assert teller.told_records(MODULE) == () and comms.calls == []


def test_a_dry_run_sends_no_heads_up(clock, comms, monkeypatch):
    comms.deliveries = {"lead": "held-cold"}
    monkeypatch.setattr(teller, "_check_as", lambda *a, **k: SendResult("would-send"))
    told = alert(dry_run=True)
    assert told.state == "would-send" and comms.calls == []


# --------------------------------------------------------------- the heads-up name

def test_heads_up_to_wins_over_the_queue_owner(clock, monkeypatch):
    write_config(None, '[policy]\nqueue_owner = "owner"\nheads_up_to = "watcher"\n')
    fake = Comms({"lead": "held-cold"})
    monkeypatch.setattr(teller, "_send_as", fake)
    alert()
    assert len(fake.to("watcher")) == 1 and fake.to("owner") == []


def test_an_empty_heads_up_to_sends_to_the_queue_owner(clock, monkeypatch):
    write_config(None, '[policy]\nqueue_owner = "owner"\n')
    fake = Comms({"lead": "held-cold"})
    monkeypatch.setattr(teller, "_send_as", fake)
    alert()
    assert len(fake.to("owner")) == 1


def test_neither_name_set_sends_none(clock, monkeypatch):
    write_config(None, "")
    fake = Comms({"lead": "held-cold"})
    monkeypatch.setattr(teller, "_send_as", fake)
    alert()
    assert [names for names, _text in fake.calls] == [("lead",)]


def test_heads_up_to_naming_the_cold_lead_sends_none(clock, monkeypatch):
    write_config(None, '[policy]\nqueue_owner = "owner"\nheads_up_to = "lead@global"\n')
    fake = Comms({"lead": "held-cold"})
    monkeypatch.setattr(teller, "_send_as", fake)
    alert()
    assert [names for names, _text in fake.calls] == [("lead",)]
