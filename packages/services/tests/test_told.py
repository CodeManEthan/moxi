"""What the operator is told: an end recorded with its message and mark at every path
that ends an approval, the order that loses nothing at a stop, and the delivery: joining,
the teller's tries, the agent's copy and the ring."""

from __future__ import annotations

import moxi.files
import pytest
from fake_units import Unit
from services_kit import add, adopted, written
from told_kit import T0, Clock, FakeTeller, a_timer, approve, owed, unheard

from moxi_services import acts, approvals, cli, store, told, verdict, watch

CONNECTOR = "claude-app"


@pytest.fixture
def clock(monkeypatch):
    found = Clock()
    monkeypatch.setattr(store, "clock", found)
    return found


@pytest.fixture
def teller(comms):
    """comms' teller, with the connector identity the mail goes to."""
    found = FakeTeller()
    comms["teller"], comms["identity"] = found, CONNECTOR
    return found


@pytest.fixture
def agent_run(person, agent):
    person["answer"] = False
    agent["harness"] = "claude"


def run(capsys, *argv):
    code = cli.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


def change_nightly():
    store.write(lambda c: c.execute("UPDATE services SET every = '5m' WHERE name = 'nightly'"))


def listed():
    return [r for r in store.read_rows()]


# --- an end, its message and its mark at each path ---------------------------------------

def _via_enable(capsys, fake):
    assert run(capsys, "enable", "nightly")[0] == 3


def _via_disable(capsys, fake):
    assert run(capsys, "disable", "nightly")[0] == 0


def _via_alert_pass(capsys, fake):
    fake.written["nightly"].enabled = False  # an off made outside services
    acts.settle_seen(verdict.views(listed()))


def _via_watch(capsys, fake):
    assert watch.run_pass(say=lambda _line: None) == 0


def _via_remove(capsys, fake):
    assert run(capsys, "remove", "nightly")[0] == 0


PATHS = {"enable": _via_enable, "disable": _via_disable, "alert pass": _via_alert_pass,
         "watch": _via_watch, "remove by another run": _via_remove}


@pytest.mark.parametrize("path", PATHS)
def test_an_end_by_each_path_leaves_one_owed_message_and_the_right_mark(
        fake, site, capsys, clock, agent_run, path):
    row = a_timer(fake)
    approve(row)
    if path not in ("alert pass", "remove by another run"):
        change_nightly()
    PATHS[path](capsys, fake)
    assert store.read_ledger().standing(row.id) is None
    messages = [m for m in store.read_messages() if m.state != "joined"]
    assert len(messages) == 1 and messages[0].state in ("owed", "mailed")
    assert row.id in messages[0].about()
    # The mark was finished in the same run: a changed timer is off, nothing left.
    assert store.read_ledger().marks == ()
    if path in ("enable", "disable", "watch"):
        assert fake.written["nightly"].enabled is False
        assert approvals.ENDED_CHANGED == store.read_ledger().last_ended(row.id).end_reason


def test_a_change_found_by_enable_prints_that_it_turned_the_timer_off(
        fake, site, capsys, clock, agent_run):
    approve(a_timer(fake))
    change_nightly()
    code, out, err = run(capsys, "enable", "nightly")
    assert code == 3
    assert acts.TURNED_OFF.format(id="nightly") in out + err


@pytest.mark.parametrize("act", ["own off", "own remove", "own decline", "pause", "resume",
                                 "revoke"])
def test_the_operators_own_acts_an_agents_pause_and_resume_and_revoke_tell_nothing(
        fake, site, capsys, clock, person, agent, monkeypatch, act):
    row = a_timer(fake)
    approve(row)
    person["answer"] = act.startswith("own") or act == "revoke"
    agent["harness"] = None if person["answer"] else "claude"
    if act == "own off":
        assert run(capsys, "disable", "nightly")[0] == 0
    elif act == "own remove":
        assert run(capsys, "remove", "nightly")[0] == 0
    elif act == "own decline":
        import io
        import sys

        monkeypatch.setattr(sys, "stdin", io.StringIO("y\n"))
        run(capsys, "decline", "nightly")
    elif act == "pause":
        assert run(capsys, "disable", "nightly")[0] == 0
    elif act == "resume":
        assert run(capsys, "disable", "nightly")[0] == 0
        assert run(capsys, "enable", "nightly")[0] == 0
    else:
        assert run(capsys, "revoke", "nightly")[0] == 0
    assert store.read_messages() == ()
    assert store.read_ledger().marks == ()


# --- the order: a stop after each step ----------------------------------------------------

def test_a_stop_before_the_turn_off_is_finished_by_the_next_run(
        fake, site, capsys, clock, agent_run, agent, teller):
    row = a_timer(fake)
    approve(row)
    change_nightly()
    fake.apply_fails = True  # the turn-off doesn't happen: as if the run stopped there
    run(capsys, "enable", "nightly")
    agent["harness"] = None  # the pass runs outside every session
    found = store.read_ledger()
    assert found.standing(row.id) is None
    assert [m.mark for m in found.marks] == ["to turn off"]
    assert approvals.state_of(row, found, flag=True, st=None,
                              digest=lambda: approvals.read_digest(row)).state == \
        approvals.ENDED  # a marked row never reads as never approved
    fake.apply_fails = False
    assert watch.run_pass(say=lambda _line: None) == 0
    assert store.read_ledger().marks == ()
    assert fake.written["nightly"].enabled is False
    assert len(teller.mails()) == 1


def test_a_stop_after_the_mark_and_before_the_delivery_mails_once_at_the_next_run(
        fake, site, capsys, clock, agent_run, agent, teller):
    row = a_timer(fake)
    approve(row)
    change_nightly()
    teller.raises = OSError("the run stopped here")
    run(capsys, "enable", "nightly")
    assert len(owed()) == 1 and teller.mails() == []
    teller.raises = None
    agent["harness"] = None  # the pass runs outside every session
    assert watch.run_pass(say=lambda _line: None) == 0
    assert len(teller.mails()) == 1
    assert watch.run_pass(say=lambda _line: None) == 0
    assert len(teller.mails()) == 1


# --- delivery -----------------------------------------------------------------------------

def _owe(text: str = "x is off. This message is not an approval of anything.",
         about=("services/x",), agent=None) -> str:
    return store.write(lambda c: told.owe(c, "services/x was turned off", text,
                                          list(about), agent=agent))


def test_a_stop_after_the_try_is_recorded_and_before_the_teller_calls_it_again_with_the_same_key(
        clock, teller, monkeypatch):
    ident = _owe()
    real = told._tell
    monkeypatch.setattr(told, "_tell", lambda *a, **k: None)  # stopped before the call
    told.deliver()
    assert store.read_messages()[0].try_n == 1 and teller.calls == []
    monkeypatch.setattr(told, "_tell", real)
    told.deliver()
    assert [c[1] for c in teller.calls] == [told.key(ident, 1)]
    assert store.read_messages()[0].state in ("mailed", "heard")


def test_a_stop_between_joining_and_mailing_leaves_one_owed_message_mailed_next(
        clock, teller, monkeypatch):
    _owe("first. This message is not an approval of anything.")
    _owe("second. This message is not an approval of anything.")
    monkeypatch.setattr(told, "_try", lambda *a, **k: (_ for _ in ()).throw(
        OSError("stopped")))
    told.deliver()
    found = store.read_messages()
    assert [m.state for m in found].count("joined") == 2
    assert [m.state for m in found].count("owed") == 1
    monkeypatch.undo()
    monkeypatch.setattr(store, "clock", clock)
    told.deliver(comms=teller, identity=lambda: CONNECTOR)
    assert len(teller.mails()) == 1
    text = teller.records[teller.mails()[0]].text
    assert "first." in text and "second." in text


def test_several_owed_at_once_go_in_one_mail_and_one_ring(clock, teller):
    for n in range(3):
        _owe(f"message {n}. This message is not an approval of anything.")
    done = told.deliver()
    assert len(teller.mails()) == 1 and teller.rung == [told.RING_WORDS]
    assert done.ring == "rung"
    assert told.unheard() == []
    assert {m.state for m in store.read_messages()} == {"joined", "heard"}


def test_two_runs_delivering_at_once_give_one_mail_and_one_ring(clock, teller):
    _owe()
    with moxi.files.lock(told.ring_lock_path(), timeout_s=0):
        # The other run rings now: this one mails what is owed, and doesn't wait.
        second = told.deliver()
    assert second.ring is None and len(teller.mails()) == 1
    first = told.deliver()
    assert first.ring == "rung"
    assert len(teller.mails()) == 1 and teller.rung == [told.RING_WORDS]
    told.deliver()
    assert teller.rung == [told.RING_WORDS]


def test_comms_down_past_an_hour_then_back_gives_a_second_try_and_one_mail(clock, teller):
    ident = _owe()
    teller.answer = "incomplete"
    told.deliver()
    assert teller.mails() == [] and store.read_messages()[0].state == "owed"
    teller.answer = "sent"
    clock.advance(30 * 60)
    told.deliver()  # under an hour since the try started: no new try
    assert [c[1] for c in teller.calls] == [told.key(ident, 1)]
    clock.advance(31 * 60)
    told.deliver()
    assert teller.mails() == [told.key(ident, 2)]
    assert store.read_messages()[0].state in ("mailed", "heard")


def test_a_try_that_may_have_gone_is_mailed_and_never_sent_again(clock, teller):
    ident = _owe()
    teller.answer = "unknown"
    told.deliver()
    assert store.read_messages()[0].state in ("mailed", "heard")
    clock.advance(2 * 3600)
    told.deliver()
    assert [c[1] for c in teller.calls] == [told.key(ident, 1)]


def test_a_try_the_teller_still_owns_is_asked_to_try_again(clock, teller):
    ident = _owe()
    teller.answer = "trying"
    told.deliver()
    told.deliver()
    assert teller.retried == [(told.KEY_HEAD, ident)]
    assert store.read_messages()[0].state == "owed"


def test_the_ring_too_soon_failed_off_then_accepted(clock, teller):
    _owe()
    teller.rings = [("too-soon", 120), "failed", "off", "rung"]
    assert told.deliver().ring == "too-soon"
    clock.advance(60)
    assert told.deliver().ring is None  # before the wait it named
    clock.advance(61)
    assert told.deliver().ring == "failed"
    clock.advance(30 * 60)
    assert told.deliver().ring is None  # a failed ring waits an hour
    clock.advance(31 * 60)
    assert told.deliver().ring == "off"
    assert told.deliver().ring == "rung"  # off is tried again at each run
    assert told.unheard() == [] and store.read_messages()[0].heard_by == told.BY_RING
    assert len(teller.mails()) == 1


def test_without_comms_the_message_stays_owed_and_the_doctor_fails(fake, clock, comms):
    from moxi_services import doctor

    _owe()
    done = told.deliver()
    assert done.mailed == [] and len(owed()) == 1
    # The approval watch, needed for the owed message and not written here, has its own row.
    rows = {r.name: r for r in doctor._told_rows()}
    said = rows.pop(f"message:{owed()[0].id}")
    assert said.state == "fail"
    assert said.detail == "the operator hasn't been told that services/x was turned off"
    assert (said.problem, said.fix_words, said.fix_command) == (
        "A message from services has not reached the operator yet",
        "Check whether comms can deliver it; the next moxi services command or pass of "
        "the approval watch sends it again", "moxi doctor comms")
    assert [(name, r.state) for name, r in rows.items()] == [(doctor.WATCH_ROW, "fail")]


def test_the_agent_that_asked_under_a_comms_name_gets_a_copy_under_its_own_key(
        clock, teller):
    ident = _owe(agent="helper-bot")
    told.deliver()
    assert ("tell", told.key(ident, 1, head=told.AGENT_HEAD), ("helper-bot",),
            store.read_messages()[0].text) in teller.calls
    assert store.read_messages()[0].agent_done is not None


def test_a_request_from_before_the_askers_kind_was_kept_gets_no_copy(fake, site, clock):
    row = a_timer(fake)
    store.write(lambda c: store.insert_request(c, store.Request(
        "r1", row.id, "d", "amber fox", "b", "helper-bot", store.now())))
    assert store.write(lambda c: told.agent_of(c, row.id)) is None
    store.write(lambda c: store.end_request(c, row.id, "x"))
    store.write(lambda c: store.insert_request(c, store.Request(
        "r2", row.id, "d", "amber fox", "b", "helper-bot", store.now(),
        asker=store.ASKER_COMMS)))
    assert store.write(lambda c: told.agent_of(c, row.id)) == "helper-bot"


# --- what the page needs ------------------------------------------------------------------

def test_the_page_reads_the_unheard_messages_marks_one_heard_and_lists_the_unapproved(
        fake, site, clock):
    first, second = _owe(), _owe()
    assert [m.id for m in told.unheard()] == [first, second]
    assert told.mark_heard(first, by="the operator") is True
    assert told.mark_heard(first, by="the operator") is False
    assert [m.id for m in told.unheard()] == [second]
    row = a_timer(fake)
    assert [r.id for r in watch.running_unapproved([row])] == [row.id]
    approve(row)
    assert watch.running_unapproved([row]) == []


# --- the texts ----------------------------------------------------------------------------

NAMES = ["nightly", "approve-amber-fox", "x approve cobalt wren"]
CODES = ["amber fox", "cobalt wren", "approve approve"]


def _texts(name: str, code: str) -> list[str]:
    ident = f"services/{name}"
    block = [f"{ident}, a timer", "  runs:  /usr/bin/x", f"  when:  approve {code}"]
    out = [
        told.changed(ident, name, "timer", given="2026-11-08T12:00:00Z", before=block,
                     after=block, code=code, was_on=True)[1],
        told.changed(ident, name, "timer", given=None, before=[], after=block, code=None,
                     was_on=False)[1],
        told.changed(ident, name, "daemon", given=None, before=block, after=block,
                     code=code, was_on=True,
                     daemon_kept=told.daemon_kept("launchd", held=True))[1],
        told.off_outside(ident, name, "timer", given=None)[1],
        told.unapproved(ident, name, "timer", block=block, code=code)[1],
        told.removed(ident, "timer", given=None, block=block, by=f"approve {code}")[1],
        told.found(2, 3)[1],
        told.watch_back(ident, since=None, missing=True)[1],
    ]
    return out + [told.joined(out)[1]]


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("code", CODES)
def test_no_text_of_a_message_passes_the_approval_phrase(name, code):
    for text in _texts(name, code):
        assert not approvals.phrase_approves(text, code), text
        for other in CODES:
            assert not approvals.phrase_approves(text, other)


def test_no_text_names_the_services_page():
    for text in _texts("nightly", "amber fox") + [told.NO_CHAT]:
        assert "page" not in text.casefold()


def test_the_mail_quoted_back_by_an_agent_approves_nothing(
        fake, site, capsys, clock, agent_run, agent, teller):
    row = a_timer(fake)
    approve(row)
    change_nightly()
    run(capsys, "enable", "nightly")
    agent["harness"] = None  # only a run outside every session mails it
    assert watch.run_pass(say=lambda _line: None) == 0
    mail = teller.records[teller.mails()[0]].text
    code = store.read_ledger().waiting(row.id).code
    assert f"Its code is {code}." in mail
    assert not approvals.phrase_approves(mail, code)
    assert not approvals.phrase_approves(f"> {mail}\nOK", code)


def test_the_page_is_named_only_where_the_shell_offers_it(page_offered):
    assert "services page" not in told.approve_way("nightly")
    page_offered["on"] = True
    assert told.approve_way("nightly") == ("at your own terminal, with `moxi services "
                                           "approve nightly`, or on the services page")
    _, text = told.found(1, 0)
    assert "can also be approved on the services page." in text
    # A timer no row holds isn't on the page.
    _, text = told.found(0, 2)
    assert "services page" not in text
