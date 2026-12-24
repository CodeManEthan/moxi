"""The watch's message is the ask: the launcher sends it with no agent behind it, and a
plain yes to it does at the next pass what the message asked, for the version it showed;
against fake units, a stand-in for the launcher's API at its later interface and a
stand-in for comms' teller."""

from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace

import moxi.config
import pytest

from moxi_services import acts, approvals, asking, state, store, told, watch

from fake_units import Unit
from services_kit import add, adopted
from told_kit import Clock, FakeTeller, a_timer, approve, owed
from test_approvals import FakeComms, run
from test_asking import FakeLauncher

CONNECTOR = "claude-app"


class Unattended(FakeLauncher):
    """The launcher at its later interface: `no_agent` asks, with `asker` and `later`."""

    def __init__(self):
        super().__init__()
        self.no_agent: list[bool] = []
        self.later = False
        self.rings = True
        #: no launcher ask can go for good (comms without such marks, or no door).
        self.gone = False
        self.read_raises: BaseException | None = None

    def ask_approval(self, module, words, digest, command, *, no_agent=False):
        self.no_agent.append(no_agent)
        if no_agent and self.gone:
            self.asked.append((words, digest, list(command)))
            return SimpleNamespace(id=None, state=None, outcome="no-door", asker=None,
                                   later=False, replies=False, door=None,
                                   lines=("no-door: nobody can answer this here",))
        found = super().ask_approval(module, words, digest, command)
        row = self.rows[found.id]
        if not no_agent and row.get("asker", "") is None:
            row["asker"] = "an-agent"  # an agent that asks it later takes it on
        row.setdefault("asker", None if no_agent else "an-agent")
        return self._with(found)

    def _with(self, found):
        row = self.rows.get(found.id, {})
        lines = tuple(found.lines) + (("the chat was rung",) if self.rings else ())
        return SimpleNamespace(**{**vars(found), "asker": row.get("asker"),
                                  "later": self.later, "lines": lines})

    def read_approval(self, module, rid):
        if self.read_raises is not None:
            raise self.read_raises
        return self._with(super().read_approval(module, rid))


@pytest.fixture
def clock(monkeypatch):
    found = Clock()
    monkeypatch.setattr(store, "clock", found)
    return found


@pytest.fixture
def teller(comms):
    found = FakeTeller()
    comms["teller"], comms["identity"] = found, CONNECTOR
    return found


@pytest.fixture
def ask(launcher):
    found = Unattended()
    # One launcher: an agent's command loads it at 12, the watch at its later interface.
    launcher["unattended"] = launcher["api"] = found
    return found


def change_nightly(every: str = "5m"):
    store.write(lambda c: c.execute("UPDATE services SET every = ? WHERE name = 'nightly'",
                                    (every,)))


def a_pass() -> None:
    assert watch.run_pass(say=lambda _line: None) == 0


def messages() -> list[store.Message]:
    return list(store.read_messages())


def changed_off(fake):
    """A timer the operator approved, changed and turned off by a pass."""
    row = a_timer(fake)
    approve(row)
    change_nightly()
    a_pass()
    return row


def test_a_yes_turns_the_version_shown_on_at_the_next_pass_once(fake, site, clock, ask,
                                                                teller):
    row = changed_off(fake)
    assert fake.written["nightly"].enabled is False
    [message] = messages()
    assert message.asks == store.ASK_ON and message.ask_state == store.ASK_ASKED
    assert ask.no_agent == [True] and message.rid == "r0001"
    words = ask.asked[0][0]
    assert "Answer yes to this message" in words and "within 15 minutes" in words
    assert "code" not in words.casefold() and teller.mails() == []
    assert message.state == told.HEARD  # the launcher's ring, and services' none
    assert teller.rung == []
    ask.answer("r0001", "yes")
    a_pass()
    assert fake.written["nightly"].enabled is True
    ledger = store.read_ledger()
    found, request = ledger.standing(row.id), ledger.request(message.request)
    assert found.way == "launcher" and found.digest == request.digest
    assert request.end_reason == approvals.ENDED_APPROVED
    a_pass()
    assert len([a for a in store.read_ledger().approvals if a.way == "launcher"]) == 1


def test_a_row_changed_after_the_message_stays_off_and_is_asked_anew(fake, site, clock,
                                                                     ask, teller):
    row = changed_off(fake)
    ask.answer("r0001", "yes")
    change_nightly("7m")
    a_pass()
    assert fake.written["nightly"].enabled is False
    assert store.read_ledger().standing(row.id) is None
    asked = [m for m in messages() if m.ask_state == store.ASK_ASKED]
    assert len(asked) == 1 and asked[0].rid == "r0002"


def test_a_no_is_a_decline_and_the_row_stays_off(fake, site, clock, ask, teller):
    row = changed_off(fake)
    ask.answer("r0001", "no")
    a_pass()
    assert fake.written["nightly"].enabled is False
    assert store.read_ledger().decline(row.id) is not None
    assert messages()[0].ask_state == store.ASK_DONE


@pytest.mark.parametrize("over", ["expired", "unknown"])
def test_no_answer_leaves_it_off_and_asks_nothing_again(fake, site, clock, ask, teller,
                                                        over):
    changed_off(fake)
    if over == "expired":
        ask.rows["r0001"]["state"] = "expired"
    else:
        del ask.rows["r0001"]
    a_pass()
    a_pass()
    assert fake.written["nightly"].enabled is False and len(ask.asked) == 1


def test_inside_a_session_nothing_is_sent_and_no_try_is_counted(fake, site, clock, ask,
                                                                teller, agent):
    row = a_timer(fake)
    approve(row)
    change_nightly()
    agent["harness"] = "claude"
    a_pass()
    [message] = owed()
    assert message.try_n is None and ask.asked == [] and teller.mails() == []
    agent["harness"] = None
    a_pass()
    assert messages()[0].ask_state == store.ASK_ASKED


def test_without_the_launcher_it_is_mains_mail_with_the_code(fake, site, clock, teller,
                                                             launcher):
    row = changed_off(fake)
    [mail] = teller.mails()
    code = store.read_ledger().waiting(row.id).code
    assert f"Its code is {code}." in teller.records[mail].text
    assert messages()[0].ask_state == store.ASK_MAIL


def test_comms_down_holds_the_mail_for_an_hour_then_mails_it(fake, site, clock, ask,
                                                             teller):
    ask.no_door, ask.later = True, True
    changed_off(fake)
    assert teller.mails() == [] and messages()[0].ask_state == store.ASK_LATER
    clock.advance(told.NEXT_TRY_S + 1)
    a_pass()
    assert len(teller.mails()) == 1


def test_an_agents_ask_there_first_makes_it_mains_mail(fake, site, clock, ask, teller):
    row = a_timer(fake)
    approve(row)
    change_nightly()
    ask.rows["r0009"] = dict(state="asked", used=False, asker="an-agent", digest=None)
    real = ask.ask_approval

    def agent_first(module, words, digest, command, *, no_agent=False):
        ask.rows["r0009"]["digest"] = digest
        return real(module, words, digest, command, no_agent=no_agent)
    ask.ask_approval = agent_first
    a_pass()
    [mail] = teller.mails()
    assert "The same question waits for an answer there" in teller.records[mail].text
    assert messages()[0].ask_state == store.ASK_MAIL


def test_the_watch_stays_while_its_ask_waits(fake, site, clock, ask, teller):
    changed_off(fake)
    # The message is heard (rung), and no approval stands: the ask alone keeps it.
    assert watch.declared_name() is not None


def test_the_three_endings_are_the_texts():
    assert told.ask_end(store.ASK_ON, "nightly").startswith(
        "It stays off until you approve the new version. Answer yes to this message")
    assert "the old version goes on" in told.ask_end(store.ASK_REPLACE, "nightly")
    assert told.ask_end(store.ASK_APPROVE, "nightly").endswith(
        "To turn it off: `moxi services disable nightly`.")
    assert told.within() == "15 minutes"


# --- each row of the table -----------------------------------------------------------------

@pytest.fixture
def agent_run(person, agent):
    person["answer"] = False
    agent["harness"] = "claude"


def watch_there(fake) -> None:
    """The watch's own unit written and on, as the pass's install left it, so that a
    command finds nothing of it to tell."""
    name = watch.declared_name()
    if name is not None:
        fake.written[name] = Unit("timer", enabled=True)


def as_operator(person, agent) -> None:
    person["answer"], agent["harness"] = True, None


def held_daemon(fake):
    """An adopted daemon the operator approved, changed: the old version runs, the new
    one is held back."""
    fake.foreign["site.service"] = Unit("daemon", enabled=True, active=True)
    row = add(**adopted("site", kind="daemon", unit="site.service", enabled=True))
    approve(row)
    fake.definitions["site.service"] = (("site.service", "ExecStart", "/usr/bin/site --new"),)
    a_pass()
    return row


def running_unapproved(fake):
    """An adopted daemon found running with no approval."""
    fake.foreign["site.service"] = Unit("daemon", enabled=True, active=True)
    row = add(**adopted("site", kind="daemon", unit="site.service", enabled=True))
    a_pass()
    return row


def acts_since(fake, since: int) -> list:
    return [c for c in fake.calls[since:] if c[0] in ("start", "restart", "enable")]


def since_then(capsys, fake, person, agent, how: str) -> None:
    """The row as the agent left it since the message: untouched, paused (an agent's
    disable) or stopped."""
    if how == "untouched":
        return
    watch_there(fake)
    person["answer"], agent["harness"] = False, "claude"
    code, _out, err = run(capsys, "disable" if how == "paused" else "stop", "site")
    assert code == 0, err
    as_operator(person, agent)


def test_the_words_of_each_ask_and_mains_mail_beside_them(fake, site, clock, ask, teller):
    changed_off(fake)
    [message] = messages()
    assert message.ask_text.startswith("Moxi turned off services/nightly, a timer you "
                                       "approved on ")
    assert "because it changed.\nBefore:" in message.ask_text
    assert message.ask_text.endswith(told.ask_end(store.ASK_ON, "nightly"))
    # main's mail is kept whole beside the words, for the day it is mailed
    assert "It stays off until you approve the new version." in message.text
    assert f"Its code is {store.read_ledger().waiting('services/nightly').code}." in \
        message.text


@pytest.mark.parametrize("how", ["untouched", "paused", "stopped"])
def test_a_yes_to_start_the_new_version_starts_it_only_where_the_old_one_runs(
        fake, site, capsys, clock, ask, teller, person, agent, how):
    row = held_daemon(fake)
    [message] = messages()
    assert message.asks == store.ASK_REPLACE and message.ask_state == store.ASK_ASKED
    assert "a daemon you approved on" in message.ask_text
    assert "held back" not in message.ask_text
    assert message.ask_text.endswith(told.ask_end(store.ASK_REPLACE, "site"))
    since_then(capsys, fake, person, agent, how)
    ask.answer(message.rid, "yes")
    before = len(fake.calls)
    a_pass()
    found = store.read_ledger().standing(row.id)
    assert found is not None and found.way == "launcher"
    assert fake.held_refs == set()
    restarted = [c for c in acts_since(fake, before) if c[0] == "restart"]
    assert len(restarted) == (1 if how == "untouched" else 0)
    assert [c for c in acts_since(fake, before) if c[0] != "restart"] == []


@pytest.mark.parametrize("how", ["untouched", "paused", "stopped"])
def test_a_yes_to_approve_it_as_it_is_starts_nothing(fake, site, capsys, clock, ask, teller,
                                                     person, agent, how):
    row = running_unapproved(fake)
    [message] = messages()
    assert message.asks == store.ASK_APPROVE and message.ask_state == store.ASK_ASKED
    assert message.ask_text.startswith("services/site is running and you never approved "
                                       "it. It runs:")
    assert message.ask_text.endswith("To turn it off: `moxi services disable site`.")
    since_then(capsys, fake, person, agent, how)
    ask.answer(message.rid, "yes")
    before = len(fake.calls)
    a_pass()
    assert store.read_ledger().standing(row.id) is not None
    assert acts_since(fake, before) == []


# --- changes, at each moment ----------------------------------------------------------------

@contextmanager
def waits_for_the_lock(monkeypatch, first):
    """The core lock as one the pass waits for: `first` runs before the first take."""
    real, left = acts._locked, [first]

    @contextmanager
    def locked(*args, **kwargs):
        if left:
            left.pop()()
        with real(*args, **kwargs):
            yield
    monkeypatch.setattr(acts, "_locked", locked)
    yield
    monkeypatch.setattr(acts, "_locked", real)


def test_a_change_while_the_pass_waits_for_the_core_lock_stays_off(fake, site, clock, ask,
                                                                   teller, monkeypatch):
    row = changed_off(fake)
    ask.answer("r0001", "yes")
    with waits_for_the_lock(monkeypatch, lambda: change_nightly("7m")):
        asking.read_asks([])
    assert fake.written["nightly"].enabled is False
    assert store.read_ledger().standing(row.id) is None
    assert ask.rows["r0001"]["used"] is False
    assert [m.ask_state for m in messages()] == [store.ASK_REPLACED, None]


def _no_digest(monkeypatch):
    monkeypatch.setattr(approvals, "read_digest",
                        lambda row, **k: approvals.Digest(None, problem="unreadable"))


def _no_supervisor(monkeypatch):
    real = state.read_one
    monkeypatch.setattr(state, "read_one", lambda row: SimpleNamespace(
        **{**vars(real(row)), "state": "unknown"}))


def _no_history(monkeypatch):
    monkeypatch.setattr(approvals, "_switch_of", lambda row: ("services", "nightly.on"))

    def unreadable(*a, **k):
        raise OSError("the history is gone")
    monkeypatch.setattr(moxi.config, "history", unreadable)


@pytest.mark.parametrize("read", ["answer", "digest", "supervisor", "history"])
def test_a_failing_read_leaves_it_off_and_the_next_pass_reads_again(fake, site, clock, ask,
                                                                    teller, monkeypatch,
                                                                    read):
    row = changed_off(fake)
    ask.answer("r0001", "yes")
    with monkeypatch.context() as patched:
        if read == "answer":
            ask.read_raises = OSError("comms is down")
        else:
            {"digest": _no_digest, "supervisor": _no_supervisor,
             "history": _no_history}[read](patched)
        lines: list[str] = []
        asking.read_asks(lines)
    ask.read_raises = None
    # an answer that can't be read is no answer yet; the others say so
    assert read == "answer" or any("is read again at the next pass" in line
                                   for line in lines), lines
    ledger = store.read_ledger()
    assert fake.written["nightly"].enabled is False and ledger.standing(row.id) is None
    assert ledger.decline(row.id) is None and ledger.waiting(row.id) is not None
    assert messages()[0].ask_state == store.ASK_ASKED
    a_pass()
    assert fake.written["nightly"].enabled is True
    assert store.read_ledger().standing(row.id) is not None


@pytest.mark.parametrize("enable", [False, True])
def test_a_change_between_writing_and_asking_never_asks_the_old_words(
        fake, site, capsys, clock, ask, teller, person, agent, enable):
    row = a_timer(fake)
    approve(row)
    change_nightly()
    agent["harness"] = "claude"
    a_pass()  # inside a session: written, not asked
    [old] = owed()
    change_nightly("7m")
    if enable:
        watch_there(fake)
        person["answer"] = False
        assert run(capsys, "enable", "nightly")[0] == 75
    as_operator(person, agent)
    a_pass()
    assert old.ask_text not in [words for words, _d, _c in ask.asked]
    replaced = next(m for m in messages() if m.id == old.id)
    assert replaced.ask_state == store.ASK_REPLACED and replaced.state == told.JOINED
    [new] = [m for m in messages() if m.id != old.id]
    assert new.request == store.read_ledger().waiting(row.id).id
    if enable:
        # the agent's ask was there first: main's mail, the one request asked once
        assert new.ask_state == store.ASK_MAIL and len(ask.rows) == 1
        [mail] = teller.mails()
        assert "The same question waits for an answer there" in teller.records[mail].text
    else:
        assert new.ask_state == store.ASK_ASKED and ask.asked[-1][0] == new.ask_text
        assert teller.mails() == []
    assert fake.written["nightly"].enabled is False


def test_an_agents_enable_while_the_ask_waits_sends_nothing_and_takes_it_on(
        fake, site, capsys, clock, ask, teller, person, agent):
    row = changed_off(fake)
    watch_there(fake)
    person["answer"], agent["harness"] = False, "claude"
    assert run(capsys, "enable", "nightly")[0] == 75
    as_operator(person, agent)
    assert list(ask.rows) == ["r0001"] and ask.rows["r0001"]["asker"] == "an-agent"
    assert len(messages()) == 1
    assert teller.mails() == []
    ask.answer("r0001", "yes")
    a_pass()
    a_pass()
    assert fake.written["nightly"].enabled is True
    assert len([a for a in store.read_ledger().approvals if a.row == row.id
                and a.ended is None]) == 1


def test_the_code_of_the_same_request_still_approves(fake, site, capsys, clock, ask, teller,
                                                     comms, person, agent):
    row = changed_off(fake)
    watch_there(fake)
    chat = FakeComms()
    comms["api"] = chat
    chat.message(7, f"approve {store.read_ledger().waiting(row.id).code}")
    person["answer"], agent["harness"] = False, "claude"
    code, _out, err = run(capsys, "enable", "nightly", "--approved", "comms:7")
    assert code == 0, err
    assert fake.written["nightly"].enabled is True
    assert store.read_ledger().standing(row.id).way == "comms"
    as_operator(person, agent)
    a_pass()
    assert messages()[0].ask_state == store.ASK_DONE


@pytest.mark.parametrize("act", ["disable", "revoke", "remove"])
def test_the_operators_off_after_the_yes_leaves_it_off(fake, site, capsys, clock, ask,
                                                       teller, act):
    row = changed_off(fake)
    watch_there(fake)
    ask.answer("r0001", "yes")
    assert run(capsys, act, "nightly")[0] == 0
    a_pass()
    assert fake.written.get("nightly") is None or fake.written["nightly"].enabled is False
    assert store.read_ledger().standing(row.id) is None
    assert ask.rows["r0001"]["used"] is False


def test_two_passes_that_both_read_the_ask_turn_it_on_once(fake, site, clock, ask, teller):
    row = changed_off(fake)
    ask.answer("r0001", "yes")
    [message] = messages()
    request = store.read_ledger().request(message.request)
    answer = ask.read_approval("services", "r0001")
    a_pass()
    before = len(fake.calls)
    # the second pass read the message as asked before the first acted
    acts.watch_yes(ask, answer, message, request, [])
    assert acts_since(fake, before) == []
    assert len([a for a in store.read_ledger().approvals if a.row == row.id]) == 2
    assert store.read_ledger().standing(row.id).way == "launcher"


# --- stops ----------------------------------------------------------------------------------

class Stop(BaseException):
    """The process ends here."""


def _stop_at_rid(monkeypatch):
    real = store.set_rid

    def stop(*a, **k):
        monkeypatch.setattr(store, "set_rid", real)
        raise Stop
    monkeypatch.setattr(store, "set_rid", stop)


def _stop_at_asked(monkeypatch):
    real = store.set_message

    def stop(conn, ident, **fields):
        if fields.get("ask_state") == store.ASK_ASKED:
            monkeypatch.setattr(store, "set_message", real)
            raise Stop
        return real(conn, ident, **fields)
    monkeypatch.setattr(store, "set_message", stop)


def _stop_at_heard(monkeypatch):
    real = told.mark_heard

    def stop(*a, **k):
        monkeypatch.setattr(told, "mark_heard", real)
        raise Stop
    monkeypatch.setattr(told, "mark_heard", stop)


@pytest.mark.parametrize("at", ["sent", "noted", "asked"])
def test_a_stop_after_each_step_of_the_asking_is_finished_by_the_next_pass(
        fake, site, clock, ask, teller, monkeypatch, at):
    row = a_timer(fake)
    approve(row)
    change_nightly()
    {"sent": _stop_at_rid, "noted": _stop_at_asked, "asked": _stop_at_heard}[at](monkeypatch)
    with pytest.raises(Stop):
        a_pass()
    a_pass()
    [message] = messages()
    assert message.ask_state == store.ASK_ASKED and message.rid == "r0001"
    assert list(ask.rows) == ["r0001"] and teller.mails() == []
    assert message.state == told.HEARD
    # where the launcher's ring went unnoted, services' own ring loop rings once
    assert len(teller.rung) == (1 if at == "asked" else 0)
    ask.answer("r0001", "yes")
    a_pass()
    assert fake.written["nightly"].enabled is True


# --- where it can't be asked ----------------------------------------------------------------

def test_with_no_door_or_no_marks_for_good_it_is_mains_mail_at_once(fake, site, clock, ask,
                                                                     teller):
    ask.gone = True
    row = changed_off(fake)
    [mail] = teller.mails()
    assert f"Its code is {store.read_ledger().waiting(row.id).code}." in \
        teller.records[mail].text
    assert messages()[0].ask_state == store.ASK_MAIL and ask.rows == {}


def test_several_rows_joined_are_mains_mail_and_nothing_is_asked(fake, site, clock, ask,
                                                                 teller):
    rows = [a_timer(fake, name) for name in ("nightly", "weekly")]
    for row in rows:
        approve(row)
    store.write(lambda c: c.execute("UPDATE services SET every = '5m'"))
    a_pass()
    assert ask.asked == []
    [mail] = teller.mails()
    text = teller.records[mail].text
    ledger = store.read_ledger()
    for row in rows:
        assert ledger.waiting(row.id).code in text
    assert {m.ask_state for m in messages() if m.asks} == {store.ASK_MAIL}


def test_a_marked_page_approve_of_the_watchs_ask_ends_it_at_the_next_pass(fake, site,
                                                                          clock, ask,
                                                                          teller):
    from moxi_services import pagehandlers

    row = changed_off(fake)
    [message] = messages()
    request = store.read_ledger().request(message.request)
    out = pagehandlers._approval("approve", row.id,
                                 {"request": request.id, "digest": request.digest})
    assert out.ok, out
    ledger = store.read_ledger()
    assert ledger.request(message.request).end_reason == approvals.ENDED_APPROVED
    assert ledger.standing(row.id).way == approvals.WAY_PAGE
    assert fake.written["nightly"].enabled is False
    a_pass()
    assert messages()[0].ask_state == store.ASK_DONE
