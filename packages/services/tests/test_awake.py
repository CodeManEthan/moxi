"""The awake rule: an alert its owner didn't read gets a copy in the connector identity's
mail and one ring of the operator's chat, and every key ends with a reader."""

from __future__ import annotations

import pytest
from test_alerts import DAY, FAIL, MINUTE, T0, FakeComms, Pass, quiet  # noqa: F401

import moxi.config

from moxi_services import alerts, awake

ROW = ("notes", "snapshot push")


def key_of(passed):
    return passed.told[0][0].key


def readers(passed):
    return {key[3]: reader.reader for key, reader in passed.record.readers.items()}


def rung(state="rung", wait_s=None, why=None):
    from types import SimpleNamespace

    return SimpleNamespace(state=state, wait_s=wait_s, why=why)


@pytest.mark.parametrize("delivery", ["live", "unchecked"])
def test_an_owner_who_read_it_gets_no_copy_and_no_ring(quiet, delivery):
    comms = FakeComms(delivery=delivery)
    one = Pass(comms)
    one(FAIL)
    passed = one()
    assert comms.copies() == [] and comms.rings() == []
    assert readers(passed) == {"try-1": "owner"}


@pytest.mark.parametrize("delivery", ["held-cold", "unbound", "waiting"])
def test_posted_unread_gives_one_copy_and_one_mail_ring(quiet, delivery):
    comms = FakeComms(delivery=delivery)
    one = Pass(comms)
    one(FAIL)
    passed = one()
    key = key_of(passed)
    [copy] = comms.copies()
    assert copy[3] == (*key, "awake") and copy[4] == ("claude-app",) and copy[5] is None
    assert comms.rings() == [awake.MAIL_LINE]
    reader = passed.record.readers[key]
    assert (reader.reader, reader.why, reader.copy, reader.ring) == (
        "operator", delivery, "sent", "rung")
    passed = one()
    assert len(comms.copies()) == 1 and len(comms.rings()) == 1
    assert readers(passed) == {"try-1": "operator"}


class Raising(FakeComms):
    def tell(self, module, name, *, key, to, text, heads_up=None, dry_run=False):
        if tuple(key)[-1] != "awake":
            self.calls.append(("tell", module, name, tuple(key), tuple(to), heads_up))
            raise OSError("comms' record is not writable")
        return super().tell(module, name, key=key, to=to, text=text, heads_up=heads_up,
                            dry_run=dry_run)


@pytest.mark.parametrize("comms, why", [
    (FakeComms(answer="trying"), "trying"),
    (FakeComms(answer="refused"), "incomplete (refused)"),
    (FakeComms(answer="unknown"), "unknown"),
    (FakeComms(answer="nobody"), "nobody"),
    (Raising(), "the tell raised: comms' record is not writable"),
])
def test_a_send_not_posted_gives_the_copy_and_the_ring_in_the_same_pass(quiet, comms, why):
    one = Pass(comms)
    one(FAIL)
    passed = one()
    assert len(comms.copies()) == 1 and comms.rings() == [awake.MAIL_LINE]
    [reader] = passed.record.readers.values()
    assert reader.reader == "operator" and reader.why == why


def test_with_the_copy_refused_too_the_ring_says_it_reached_no_one(quiet):
    comms = FakeComms(answer="refused", copy_answer="refused")
    one = Pass(comms)
    one(FAIL)
    passed = one()
    assert comms.rings() == [awake.NOBODY_LINE]
    [reader] = passed.record.readers.values()
    assert reader.reader == "operator" and reader.copy == "incomplete"


def test_a_short_too_soon_is_waited_out_and_rung_once_more(quiet):
    comms = FakeComms(delivery="held-cold", rings=[rung("too-soon", 30.0)])
    one = Pass(comms)
    one(FAIL)
    passed = one()
    assert one.slept == [30.0] and len(comms.rings()) == 2
    [reader] = passed.record.readers.values()
    assert (reader.reader, reader.rings) == ("operator", 2)


@pytest.mark.parametrize("answer", [rung("too-soon", 600.0), rung("failed", why="no claude")])
def test_a_long_too_soon_or_a_failed_ring_is_owed_to_the_next_pass(quiet, answer):
    comms = FakeComms(delivery="held-cold", rings=[answer])
    one = Pass(comms)
    one(FAIL)
    passed = one()
    assert one.slept == [] and readers(passed) == {"try-1": "pending"}
    assert passed.record.ring.state == answer.state
    passed = one()
    assert len(comms.rings()) == 2 and len(comms.copies()) == 1
    assert readers(passed) == {"try-1": "operator"}


def test_ringing_off_leaves_the_copy_in_the_operators_mail(quiet):
    comms = FakeComms(delivery="held-cold", rings=[rung("off", why="ringing is off")])
    one = Pass(comms)
    one(FAIL)
    passed = one()
    assert readers(passed) == {"try-1": "operator-mail"}
    assert passed.record.ring.as_dict()["why"] == "ringing is off"
    one()
    assert len(comms.rings()) == 1


def test_a_day_with_no_ring_and_no_copy_posted_is_nobody_and_a_doctor_record(quiet):
    failed = [rung("failed", why="no claude")] * 200
    comms = FakeComms(delivery="held-cold", copy_answer="refused", rings=failed)
    one = Pass(comms)
    one(FAIL)
    first = key_of(one())
    assert quiet == []
    one(step=DAY + MINUTE)
    reader = alerts.read_record().readers[first]
    assert reader.reader == "nobody"
    [(_, (module, text), kwargs)] = [call for call in quiet if call[0] == "record"]
    assert module == "services" and kwargs["key"] == "alerts undelivered"
    assert "box-1" in text and "reached no one in a day" in text


def test_two_alerts_owed_a_ring_in_one_pass_share_one_ring():
    comms = FakeComms(delivery="held-cold")
    told = []
    for digest in ("a" * 16, "b" * 16):
        key = alerts.alert_key("box-1", digest, 1)
        told.append((key, comms.tell("services", "services", key=key, to=("fleet-helper",),
                                     text="doctor on box-1: 1 row\nfailing:\n  m  r: d")))
    applied = awake.apply(comms, "fleet-helper", readers={}, told_now=told, texts={},
                          head=("doctor",), now=T0, dry_run=False, say=lambda text: None,
                          identity=lambda: "claude-app", sleep=lambda s: None)
    assert comms.rings() == [awake.MAIL_LINE] and len(comms.copies()) == 2
    assert {reader.reader for reader in applied.readers.values()} == {"operator"}


def test_cleared_lines_alone_get_no_copy_and_no_ring():
    comms = FakeComms(delivery="held-cold")
    key = alerts.alert_key("box-1", "c" * 16, 1)
    told = comms.tell("services", "services", key=key, to=("fleet-helper",),
                      text="doctor on box-1: 1 row\ncleared:\n  m  r: clear again")
    applied = awake.apply(comms, "fleet-helper", readers={}, told_now=[(key, told)],
                          texts={}, head=("doctor",), now=T0, dry_run=False,
                          say=lambda text: None, identity=lambda: "claude-app",
                          sleep=lambda s: None)
    assert applied.readers[key].reader == "not-owed"
    assert comms.copies() == [] and comms.rings() == []


def test_the_connector_identity_is_read_from_comms_settings(quiet):
    moxi.config.set_value("comms", "connector.identity", "other-app", by="test")
    assert awake.connector_identity() == "other-app"
    comms = FakeComms(delivery="held-cold")
    for step in (0, 15 * MINUTE):
        alerts.run(now=T0 + step, comms=comms, host="box-1", doctor=lambda: (FAIL, None),
                   listed=list, say=lambda text: None, sleep=lambda s: None)
    assert [copy[4] for copy in comms.copies()] == [("other-app",)]


def test_a_later_try_of_a_digest_that_reached_the_operator_gets_no_copy(quiet):
    comms = FakeComms(answer="refused")
    one = Pass(comms)
    one(FAIL)
    one()
    assert len(comms.copies()) == 1 and len(comms.rings()) == 1
    passed = one()
    assert [call[3][3] for call in comms.tells()] == ["try-1", "try-2"]
    assert len(comms.copies()) == 1 and len(comms.rings()) == 1
    second = passed.record.readers[comms.tells()[1][3]]
    assert (second.reader, second.copy_of) == ("operator", "try-1")


def test_a_pass_that_died_after_its_tell_is_finished_by_the_next(quiet, monkeypatch):
    comms = FakeComms(delivery="held-cold")
    one = Pass(comms)
    one(FAIL)

    def died(*args, **kwargs):
        raise RuntimeError("the pass died here")

    with monkeypatch.context() as patch:
        patch.setattr(alerts, "_awake", died)
        with pytest.raises(RuntimeError):
            one()
    assert len(comms.tells()) == 1 and comms.copies() == []
    passed = one()
    assert len(comms.tells()) == 1 and len(comms.copies()) == 1
    assert comms.rings() == [awake.MAIL_LINE]
    assert readers(passed) == {"try-1": "operator"}


def test_a_dry_run_copies_and_rings_nothing_and_says_what_would_be_owed(quiet):
    comms = FakeComms(delivery="held-cold")
    said = []
    for step, dry_run in ((0, False), (15 * MINUTE, True)):
        alerts.run(now=T0 + step, comms=comms, host="box-1", doctor=lambda: (FAIL, None),
                   listed=list, say=said.append, dry_run=dry_run,
                   identity=lambda: "claude-app", sleep=lambda s: None)
    assert comms.copies() == [] and comms.rings() == []
    assert any(text.startswith("would copy doctor/box-1/") for text in said)


@pytest.mark.parametrize(("answer", "condition"), [
    ("sent", " if fleet-helper doesn't read it (a dry run can't see that)"),
    ("refused", ""),
])
def test_a_dry_run_says_a_new_alerts_copy_hangs_on_its_owner_reading_it(
        quiet, answer, condition):
    comms, said = FakeComms(answer=answer), []
    for step, dry_run in ((0, False), (15 * MINUTE, True)):
        alerts.run(now=T0 + step, comms=comms, host="box-1", doctor=lambda: (FAIL, None),
                   listed=list, say=said.append, dry_run=dry_run,
                   identity=lambda: "claude-app", sleep=lambda s: None)
    [line] = [text for text in said if text.startswith("would copy")]
    assert line.endswith(f"to the connector identity and ring the chat{condition}")
    assert comms.copies() == [] and comms.rings() == []


def test_readers_and_the_ring_round_trip_in_the_record(quiet):
    comms = FakeComms(delivery="held-cold", rings=[rung("failed", why="no claude")])
    one = Pass(comms)
    one(FAIL)
    passed = one()
    back = alerts.read_record()
    assert back.readers == passed.record.readers and back.ring == passed.record.ring


@pytest.mark.parametrize("text, cleared", [
    ("doctor on b: 1 row\ncleared:\n  m  r: clear again", True),
    ("doctor on b: 2 rows\nfailing:\n  m  r: d\ncleared:\n  m  s: clear again", False),
    ("doctor on b: 1 row\nstill failing:\n  m  r: d", False),
])
def test_cleared_only_reads_the_sections(text, cleared):
    assert awake.cleared_only(text) is cleared
