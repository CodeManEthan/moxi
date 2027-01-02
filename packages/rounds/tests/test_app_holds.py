"""The questions a chat app holds: the puts that name their recipients, the hold each
makes for an app identity, and the record of the holds let go."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from moxi_dev.testing import PROC_WAIT_S
from test_page_acts import (  # noqa: F401 -- the kit is a fixture
    PROJECT, ROUND, kit)
from test_page_answers import OTHER, rounds  # noqa: F401 -- the fixtures

from moxi_rounds import (answering, app_holds, asks, folders, log, moving, notice_timer,
                         ruling)
from moxi_rounds import state as states

SENDER = "asker-1"
APP = "claude-app"
OTHER_APP = "call-app"
APPS = (APP, OTHER_APP)


def wait_for_sender():
    sender = app_holds._sender
    if sender is not None:
        sender.join(PROC_WAIT_S)
        assert not sender.is_alive()


@pytest.fixture(autouse=True)
def join_notice_sender(monkeypatch):
    yield
    wait_for_sender()


def request(**more) -> dict:
    return {"sender": SENDER, "ask": [], "asks": [], "on": None, "folder": None, **more}


def sent(message_id: str, *, by: str = SENDER, to=(APP,), **more) -> dict:
    """Prepare and record one send of `more`, from `by` to `to`."""
    plan = asks.prepare(request(sender=by, to=list(to), **more))["plan"]
    return asks.record(plan, message_id)


def events(holder: str, kind: str) -> list[dict]:
    project, slug = holder.split("/") if "/" in holder else (holder, None)
    home = folders.home(project)
    path = (log.round_log(home.round_dir(slug)) if slug is not None
            else log.project_log(home.rounds_dir))
    return [one for one in log.read(path) if one["type"] == kind]


def holds(identities=APPS) -> dict[tuple[str, str], app_holds.Hold]:
    return {(one.ref, one.identity): one for one in app_holds.held(identities)}


def release(hold: app_holds.Hold, reason: str = app_holds.QUIET) -> list[dict]:
    return app_holds.append([{"event": app_holds.RELEASE, "reason": reason,
                              "identity": hold.identity,
                              "items": [{"ref": hold.ref,
                                         "ends": {hold.identity: [p.key for p in hold.puts]},
                                         "putters": list(hold.putters)}]}])


# -- who a question was put to -----------------------------------------------------------

def test_a_new_question_gets_a_put_naming_whom_the_message_went_to(rounds):
    answer = sent("5001", ask=["Is the export signed?"], on=ROUND, to=(APP, "operator"))

    assert answer["failed"] is None and answer["lines"] == [f"recorded as {ROUND} Q4"]
    (asked,) = [one for one in events(ROUND, "question.asked") if one["id"] == "Q4"]
    assert asked["from"] == "comms:5001" and asked["actor"] == SENDER
    (put,) = [one for one in events(ROUND, asks.PUT) if one["id"] == "Q4"]
    assert put["record"] == "comms:5001" and put["to"] == [APP, "operator"]
    assert put["actor"] == SENDER


def test_a_put_by_ref_carries_its_recipients(rounds):
    sent("5002", asks=[f"{ROUND}:Q1"], on=ROUND, by="other-agent")

    (put,) = events(ROUND, asks.PUT)
    assert (put["id"], put["record"], put["to"], put["actor"]) == (
        "Q1", "comms:5002", [APP], "other-agent")


def test_a_request_without_recipients_writes_the_put_as_before_and_holds_nothing(rounds):
    plan = asks.prepare(request(ask=["Is the export signed?"], asks=[f"{ROUND}:Q1"],
                                on=ROUND))["plan"]
    asks.record(plan, "5003")

    (put,) = events(ROUND, asks.PUT)
    assert put["id"] == "Q1" and "to" not in put
    assert holds() == {}


def test_a_record_run_again_reuses_the_question_and_writes_no_second_put(rounds):
    plan = asks.prepare(request(ask=["Is the export signed?"], on=ROUND, to=[APP]))["plan"]

    first = asks.record(plan, "5004")
    again = asks.record(plan, "5004")

    assert first["lines"] == again["lines"] == [f"recorded as {ROUND} Q4"]
    assert [one["id"] for one in events(ROUND, "question.asked")].count("Q4") == 1
    assert [one["id"] for one in events(ROUND, asks.PUT)] == ["Q4"]


def test_a_put_that_cant_be_written_leaves_the_question_recorded(rounds, monkeypatch,
                                                                    caplog):
    from moxi_rounds.errors import Locked

    from moxi_rounds import write

    plan = asks.prepare(request(ask=["Is the export signed?"], on=ROUND, to=[APP]))["plan"]
    append = write.log.append

    def locked(path, kind, fields, **kwargs):
        if kind == asks.PUT:
            raise Locked("the round's lock", "another act", 5.0)
        return append(path, kind, fields, **kwargs)

    monkeypatch.setattr(write.log, "append", locked)
    answer = asks.record(plan, "5005")

    assert answer == {"lines": [f"recorded as {ROUND} Q4"], "failed": None, "commands": []}
    assert "who it was put to is not recorded" in caplog.text
    assert holds() == {}


# -- the held set ------------------------------------------------------------------------

def test_only_an_app_identity_holds_a_question(rounds):
    sent("5010", asks=[f"{ROUND}:Q1"], on=ROUND, to=(APP, "operator", "atlas-lead"))

    found = holds()
    assert list(found) == [(f"{ROUND}:Q1", APP)]
    assert found[(f"{ROUND}:Q1", APP)].puts[0].message == "5010"
    # The names are the ones handed in, never judged from a name's shape.
    assert app_holds.held(["operator"])[0].identity == "operator"


def test_two_putters_make_one_hold_with_both_putters(rounds):
    sent("5011", asks=[f"{ROUND}:Q1"], on=ROUND, by="first-agent")
    sent("5012", asks=[f"{ROUND}:Q1"], on=ROUND, by="second-agent")
    sent("5013", asks=[f"{ROUND}:Q1"], on=ROUND, by="first-agent")

    (hold,) = holds().values()
    assert hold.putters == ("first-agent", "second-agent")
    assert [put.message for put in hold.puts] == ["5011", "5012", "5013"]
    assert hold.latest.message == "5013"


def test_each_identity_holds_its_own(rounds):
    sent("5014", asks=[f"{ROUND}:Q1"], on=ROUND, to=APPS)

    assert set(holds()) == {(f"{ROUND}:Q1", APP), (f"{ROUND}:Q1", OTHER_APP)}


@pytest.mark.parametrize("closing", ["answered", "ruled", "parked", "withdrawn"])
def test_a_closed_question_is_held_by_nobody(rounds, closing):
    sent("5015", asks=[f"{ROUND}:Q2"], on=ROUND)
    assert set(holds()) == {(f"{ROUND}:Q2", APP)}

    if closing == "answered":
        answering.mark_answered(ROUND, "Q2", record="comms:55", by="comms", comms=None)
    elif closing == "ruled":
        ruling.rule(ROUND, item="Q2", text="A year.", said="the operator's words",
                    record="comms:55", by="atlas-lead")
    else:
        item = "park:Q2" if closing == "parked" else "withdraw:Q2"
        ruling.rule(ROUND, item=item, record="comms:56", by="atlas-lead")

    assert holds() == {}


def test_a_released_hold_ends_and_a_later_put_starts_a_fresh_one(rounds):
    sent("5016", asks=[f"{ROUND}:Q1"], on=ROUND, by="first-agent")
    sent("5017", asks=[f"{ROUND}:Q1"], on=ROUND, by="second-agent")
    (hold,) = holds().values()

    (row,) = release(hold)

    assert row["batch"] and row["at"]
    assert holds() == {}
    sent("5018", asks=[f"{ROUND}:Q1"], on=ROUND, by="third-agent")
    (fresh,) = holds().values()
    assert [put.message for put in fresh.puts] == ["5018"]
    assert fresh.putters == ("third-agent",)


def test_a_release_for_one_identity_leaves_the_others_hold(rounds):
    sent("5019", asks=[f"{ROUND}:Q1"], on=ROUND, to=APPS)
    found = holds()

    release(found[(f"{ROUND}:Q1", APP)])

    assert set(holds()) == {(f"{ROUND}:Q1", OTHER_APP)}


def test_a_moved_question_is_held_once_as_its_current_record(rounds):
    sent("5020", asks=[f"{ROUND}:Q3"], on=ROUND)
    moved = moving.move(PROJECT, f"{ROUND}:Q3", record="comms:21", by="atlas-lead")

    found = holds()

    assert list(found) == [(f"{PROJECT}:{moved.id}", APP)]
    (put,) = found[(f"{PROJECT}:{moved.id}", APP)].puts
    assert (put.holder, put.question, put.message) == (ROUND, "Q3", "5020")


def test_the_cache_reads_again_only_the_logs_that_changed(rounds, monkeypatch):
    sent("5021", asks=[f"{ROUND}:Q1"], on=ROUND)
    sent("5022", asks=[f"{OTHER}:Q1"], on=OTHER)
    assert len(holds()) == 2
    assert app_holds.cache_file().exists()

    reads: list[str] = []
    real = log.read

    def counted(path):
        reads.append(str(path))
        return real(path)

    monkeypatch.setattr(log, "read", counted)
    assert len(holds()) == 2
    assert reads == []
    sent("5023", asks=[f"{ROUND}:Q2"], on=ROUND)
    reads.clear()
    assert len(holds()) == 3
    assert len(reads) == 1 and reads[0].endswith(str(log.round_log(
        folders.home(PROJECT).round_dir("billing-export")))[-30:])


def test_the_cache_is_built_again_when_it_is_gone_or_unreadable(rounds):
    sent("5024", asks=[f"{ROUND}:Q1"], on=ROUND)
    assert len(holds()) == 1

    app_holds.cache_file().write_text("{not json", encoding="utf-8")
    assert len(holds()) == 1
    app_holds.cache_file().unlink()
    assert len(holds()) == 1


def test_an_old_put_without_recipients_is_never_a_hold(rounds):
    home = folders.home(PROJECT)
    path = log.round_log(home.round_dir("billing-export"))
    log.append(path, asks.PUT, {"id": "Q1", "record": "comms:77"}, by="old-agent")

    assert holds() == {}
    assert states.fold(log.read(path)).questions[0].put == ("comms:77",)


def test_the_record_holds_one_row_per_append_and_reads_back(rounds):
    sent("5025", asks=[f"{ROUND}:Q1"], on=ROUND)
    (hold,) = holds().values()

    release(hold, app_holds.COUNT)

    (row,) = app_holds.read_journal()
    assert row["event"] == app_holds.RELEASE and row["reason"] == app_holds.COUNT
    assert app_holds.ended([row]) == {(hold.puts[0].key, APP)}


# -- the releases ------------------------------------------------------------------------

QUIET = 45
MOST = 2


class Chat:
    """comms' record of the chat as `chat_activity` reads it, kept by hand: each call is
    `(identity, start_seq, end_seq)`, each receipt `(identity, message id, seq)`, and the
    time of an event is its sequence number in minutes."""

    def __init__(self, identities=APPS):
        self.identities = tuple(identities)
        self.calls: list[tuple[str, int, int | None]] = []
        self.handed: list[tuple[str, str, int]] = []
        self.minute = 0
        self.reads = 0

    def call(self, start: int, end: int | None, identity: str = APP) -> None:
        self.calls.append((identity, start, end))

    def hand(self, message_id: str, seq: int, identity: str = APP) -> None:
        self.handed.append((identity, message_id, seq))

    def chat_activity(self, ids=()):
        from types import SimpleNamespace as Ns

        self.reads += 1
        ended = [Ns(identity=who, start=s * 60.0, start_seq=s, end=e * 60.0, seq=e,
                    dead=False, request=f"r{s}", tool="agents")
                 for who, s, e in self.calls if e is not None]
        live = tuple(Ns(identity=who, start=s * 60.0, start_seq=s, end=None, seq=None)
                     for who, s, e in self.calls if e is None)
        receipts = tuple(Ns(identity=who, by="answer", digest="d", ids=(mid,), at=q * 60.0,
                            seq=q) for who, mid, q in sorted(self.handed, key=lambda h: h[2]))
        completed, started, latest = {}, {}, {}
        for one in ended:
            if one.identity not in completed or one.seq > completed[one.identity].seq:
                completed[one.identity] = one
            if (one.identity not in started
                    or one.start_seq > started[one.identity].start_seq):
                started[one.identity] = one
        for one in receipts:
            latest[one.identity] = one
        wanted = {str(one) for one in ids}
        return Ns(now=self.minute * 60.0, seq=0, identities=self.identities, live=live,
                  completed=completed, last_started=started, latest=latest,
                  receipts=tuple(one for one in receipts if wanted & set(one.ids)))


def switch(write_config, most: int = 10) -> None:
    write_config(f"""\
        [notices]
        timer = true
        chat_quiet_minutes = {QUIET}

        [asking]
        held_max = {most}
        """)


@pytest.fixture
def switched(rounds, write_config):
    """The kit with the counts set as an operator would set them."""
    switch(write_config)
    return rounds


@pytest.fixture
def counted(rounds, write_config):
    """The kit with quiet set and the most held at `MOST`."""
    switch(write_config, MOST)
    return rounds


def passed(chat, at=app_holds.AT_PASS):
    return app_holds.release(at=at, comms=chat)


def refs(rows) -> list[list[str]]:
    return [[item["ref"] for item in row["items"]] for row in rows]


def test_with_every_count_off_nothing_is_let_go(rounds):
    for message_id, item in (("6001", "Q1"), ("6002", "Q2"), ("6003", "Q3")):
        sent(message_id, asks=[f"{ROUND}:{item}"], on=ROUND)
    chat = Chat()
    chat.call(1, 2)
    for message_id in ("6001", "6002", "6003"):
        chat.hand(message_id, 1)
    chat.call(5, 6)
    chat.minute = 600

    for at in (app_holds.AT_PASS, app_holds.AT_CALL, app_holds.AT_PUT):
        assert passed(chat, at) == []
    assert chat.reads == 0
    assert app_holds.read_journal() == [] and len(holds()) == 3


def test_quiet_lets_go_of_every_question_handed_over_the_last_answers_too(switched):
    sent("6010", asks=[f"{ROUND}:Q1"], on=ROUND, by="first-agent")
    sent("6011", asks=[f"{ROUND}:Q2"], on=ROUND, by="second-agent")
    sent("6012", asks=[f"{ROUND}:Q3"], on=ROUND, by="first-agent")
    chat = Chat()
    chat.hand("6010", 1)
    chat.call(2, 3)
    # Handed over in the call's last answer: its receipt comes after the call ends.
    chat.hand("6011", 4)
    # 6012 was never handed over: pushed, cleared unread, or only counted in a ring.
    chat.minute = 4 + QUIET - 1
    assert passed(chat) == []

    chat.minute = 4 + QUIET
    (row,) = passed(chat)

    assert (row["reason"], row["identity"], row["spell"]) == (app_holds.QUIET, APP,
                                                              f"{APP}@4")
    assert refs([row]) == [[f"{ROUND}:Q1", f"{ROUND}:Q2"]]
    assert row["putters"] == {"first-agent": [f"{ROUND}:Q1"],
                              "second-agent": [f"{ROUND}:Q2"]}
    assert list(holds()) == [(f"{ROUND}:Q3", APP)]


def test_a_ring_into_a_long_idle_app_waits_its_whole_time_from_the_ring_once(switched):
    sent("6020", asks=[f"{ROUND}:Q1"], on=ROUND)
    chat = Chat()
    chat.call(1, 2)
    chat.hand("6020", 500)
    chat.minute = 500 + QUIET - 1
    assert passed(chat) == []

    chat.minute = 500 + QUIET
    assert refs(passed(chat)) == [[f"{ROUND}:Q1"]]
    chat.minute += 120
    assert passed(chat) == []


def test_a_call_in_flight_holds_quiet_off(switched):
    sent("6030", asks=[f"{ROUND}:Q1"], on=ROUND)
    chat = Chat()
    chat.hand("6030", 1)
    chat.call(2, None)
    chat.minute = 300

    assert passed(chat) == []
    assert list(holds()) == [(f"{ROUND}:Q1", APP)]


def test_a_call_whose_process_died_holds_quiet_off_no_longer(switched):
    sent("6035", asks=[f"{ROUND}:Q1"], on=ROUND)
    chat = Chat()
    chat.hand("6035", 1)
    # comms reads a call whose process ended in it as ended when it started.
    chat.call(2, 2)
    chat.minute = 2 + QUIET

    assert refs(passed(chat)) == [[f"{ROUND}:Q1"]]


def test_a_put_is_let_go_once_though_passes_overlap_or_run_again(switched):
    sent("6040", asks=[f"{ROUND}:Q1"], on=ROUND)
    chat = Chat()
    chat.hand("6040", 1)
    chat.minute = 1 + QUIET
    done: list[list[dict]] = []
    runs = [threading.Thread(target=lambda: done.append(passed(chat))) for _ in range(3)]
    for one in runs:
        one.start()
    for one in runs:
        one.join(PROC_WAIT_S)

    assert sorted(len(rows) for rows in done) == [0, 0, 1]
    assert len(app_holds.read_journal()) == 1
    # A pass after a restart finds the same spell released.
    sent("6041", asks=[f"{ROUND}:Q1"], on=ROUND)
    assert passed(chat) == []


def test_with_the_timer_off_quiet_lets_nothing_go_and_the_count_still_does(rounds,
                                                                          write_config):
    write_config(f"""\
        [notices]
        timer = false
        chat_quiet_minutes = {QUIET}

        [asking]
        held_max = 1
        """)
    sent("6050", asks=[f"{ROUND}:Q1"], on=ROUND)
    sent("6051", asks=[f"{ROUND}:Q2"], on=ROUND)
    chat = Chat()
    chat.hand("6050", 1)
    chat.hand("6051", 2)
    chat.minute = 900
    assert passed(chat) == []

    chat.call(3, 4)
    assert [row["reason"] for row in passed(chat, app_holds.AT_CALL)] == [app_holds.COUNT]
    assert list(holds()) == [(f"{ROUND}:Q2", APP)]


def test_past_the_most_the_oldest_seen_by_a_later_call_go(counted):
    for message_id, item in (("6060", "Q1"), ("6061", "Q2"), ("6062", "Q3")):
        sent(message_id, asks=[f"{ROUND}:{item}"], on=ROUND)
    sent("6063", asks=[f"{OTHER}:Q1"], on=OTHER)
    chat = Chat()
    for seq, message_id in enumerate(("6060", "6061", "6062", "6063"), start=1):
        chat.hand(message_id, seq)
    chat.call(10, 11)

    (row,) = passed(chat, app_holds.AT_CALL)

    assert row["reason"] == app_holds.COUNT and "spell" not in row
    assert refs([row]) == [[f"{ROUND}:Q1", f"{ROUND}:Q2"]]
    assert len(holds()) == MOST


def test_by_count_a_question_handed_in_the_last_answer_waits_for_a_later_call(counted):
    for message_id, item in (("6070", "Q1"), ("6071", "Q2"), ("6072", "Q3")):
        sent(message_id, asks=[f"{ROUND}:{item}"], on=ROUND)
    chat = Chat()
    chat.call(1, 2)
    # All three were handed over in the answer of the call that started at 1.
    for message_id in ("6070", "6071", "6072"):
        chat.hand(message_id, 3)
    assert passed(chat, app_holds.AT_CALL) == []

    chat.call(4, 5)
    assert refs(passed(chat, app_holds.AT_CALL)) == [[f"{ROUND}:Q1"]]


def test_no_receipt_no_release(switched):
    for message_id, item in (("6080", "Q1"), ("6081", "Q2"), ("6082", "Q3")):
        sent(message_id, asks=[f"{ROUND}:{item}"], on=ROUND)
    chat = Chat()
    chat.call(1, 2)
    chat.call(3, 4)
    chat.minute = 900

    assert passed(chat) == [] and passed(chat, app_holds.AT_CALL) == []
    assert len(holds()) == 3


def test_an_older_comms_or_none_lets_nothing_go(switched):
    sent("6090", asks=[f"{ROUND}:Q1"], on=ROUND)

    from types import SimpleNamespace

    assert app_holds.release(at=app_holds.AT_PASS, comms=None) == []
    assert app_holds.release(at=app_holds.AT_PASS, comms=SimpleNamespace(INTERFACE=15)) == []
    assert len(holds()) == 1


def test_a_put_checks_the_count_and_sends_nothing(counted, monkeypatch):
    chat = Chat()
    monkeypatch.setattr(app_holds, "comms_api", lambda: chat)
    for message_id, item in (("6100", "Q1"), ("6101", "Q2")):
        sent(message_id, asks=[f"{ROUND}:{item}"], on=ROUND)
        chat.hand(message_id, int(message_id) - 6099)
    chat.call(5, 6)

    sent("6102", asks=[f"{ROUND}:Q3"], on=ROUND)

    (row,) = app_holds.read_journal()
    assert row["reason"] == app_holds.COUNT and refs([row]) == [[f"{ROUND}:Q1"]]
    assert row["putters"] == {SENDER: [f"{ROUND}:Q1"]}


def test_a_completed_call_checks_the_count_and_its_failure_changes_nothing(
        counted, monkeypatch, caplog):
    chat = Chat()
    monkeypatch.setattr(app_holds, "comms_api", lambda: chat)
    for message_id, item in (("6110", "Q1"), ("6111", "Q2"), ("6112", "Q3")):
        sent(message_id, asks=[f"{ROUND}:{item}"], on=ROUND)
    for seq, message_id in enumerate(("6110", "6111", "6112"), start=1):
        chat.hand(message_id, seq)
    chat.call(10, 11)
    call = {"identity": APP, "tool": "agents", "request": "r10", "start": 600.0,
            "end": 660.0, "seq": 11}

    assert asks.PROVIDER.completed(call) is None
    assert refs(app_holds.read_journal()) == [[f"{ROUND}:Q1"]]

    def broken():
        raise OSError("the record can't be read")

    monkeypatch.setattr(app_holds, "comms_api", broken)
    assert asks.PROVIDER.completed(call) is None
    assert "the questions a chat app holds were not looked at" in caplog.text


def test_the_counts_take_no_number_below_0(rounds, write_config):
    from moxi.config import ConfigError

    from moxi_rounds import settings as own

    for key in ("[notices]\nchat_quiet_minutes = -1\n", "[asking]\nheld_max = -1\n"):
        write_config(key)
        with pytest.raises(ConfigError):
            own.load()


# -- setting aside -----------------------------------------------------------------------

def test_set_aside_ends_every_hold_of_the_question_and_leaves_it_open(switched):
    sent("6200", asks=[f"{ROUND}:Q1"], on=ROUND, by="first-agent", to=APPS)
    sent("6201", asks=[f"{ROUND}:Q1"], on=ROUND, by="second-agent")
    sent("6202", asks=[f"{ROUND}:Q2"], on=ROUND, by="second-agent")
    before = len(log.read(log.round_log(folders.home(PROJECT).round_dir("billing-export"))))

    done = app_holds.set_aside([(ROUND, "Q1", "skip that one"),
                                (ROUND, "Q2", "and that"),
                                (ROUND, "Q3", "this too")], record="page:connector/a-1@x",
                               comms=Chat())

    (row,) = done.rows
    assert done.ignored == (f"{ROUND} Q3",)
    assert (row["reason"], row["identity"], row["record"]) == (app_holds.SET_ASIDE, None,
                                                               "page:connector/a-1@x")
    assert row["said"] == {f"{ROUND}:Q1": "skip that one", f"{ROUND}:Q2": "and that"}
    assert row["putters"] == {"first-agent": [f"{ROUND}:Q1"],
                              "second-agent": [f"{ROUND}:Q1", f"{ROUND}:Q2"]}
    assert holds() == {}
    # Nothing is written to the round's log: no park and no answer.
    path = log.round_log(folders.home(PROJECT).round_dir("billing-export"))
    assert len(log.read(path)) == before
    for item in ("Q1", "Q2"):
        found = states.fold(log.read(path))
        question = next(one for one in found.questions if one.id == item)
        assert question.state == "open" and question.answered is None


def test_set_aside_needs_no_comms(switched, monkeypatch):
    sent("6210", asks=[f"{ROUND}:Q1"], on=ROUND)
    sent("6211", asks=[f"{ROUND}:Q2"], on=ROUND)
    monkeypatch.setattr(app_holds, "comms_api", lambda: None)
    # This computer's record proves the name an app's: a release let go of its hold.
    release(holds()[(f"{ROUND}:Q2", APP)])

    assert len(app_holds.set_aside([(ROUND, "Q1", "skip")], record="r").rows) == 1
    assert holds() == {}


def test_without_comms_a_name_nothing_proves_an_app_holds_nothing(switched, monkeypatch):
    sent("6212", asks=[f"{ROUND}:Q1"], on=ROUND)
    monkeypatch.setattr(app_holds, "comms_api", lambda: None)

    done = app_holds.set_aside([(ROUND, "Q1", "skip")], record="r")

    assert done.rows == () and done.ignored == (f"{ROUND} Q1",)
    assert app_holds.read_journal() == []


def test_set_aside_ends_no_hold_of_an_ordinary_recipient(switched):
    sent("6215", asks=[f"{ROUND}:Q1"], on=ROUND, by="first-agent", to=("ordinary-agent",))
    teller = Teller()

    done = app_holds.set_aside([(ROUND, "Q1", "skip")], record="r", comms=teller)

    assert done.rows == () and done.ignored == (f"{ROUND} Q1",)
    assert app_holds.read_journal() == []
    assert app_holds.send_owed(comms=teller) == [] and teller.posted == []


def test_two_names_of_one_moved_question_are_one_question(switched):
    sent("6216", asks=[f"{ROUND}:Q3"], on=ROUND)
    moved = moving.move(PROJECT, f"{ROUND}:Q3", record="comms:21", by="atlas-lead")

    assert app_holds.currents([(ROUND, "Q3"), (PROJECT, moved.id)]) == [
        f"{PROJECT}:{moved.id}"] * 2


# -- the message -------------------------------------------------------------------------

class Teller(Chat):
    """comms as the message reads it: the chat's record, where this process stands, and a
    teller that keeps each key once, runs the recheck before each try and records the
    text it would send."""

    def __init__(self, place=None, **kwargs):
        super().__init__(**kwargs)
        self.place = place
        self.deferred = False
        self.told: dict[tuple, dict] = {}
        self.posted: list[tuple[tuple, str, str]] = []

    class Fresh:
        def __init__(self, text):
            self.text = text

    def session_place(self):
        return self.place

    def _try(self, key, recheck=None):
        one = self.told[key]
        if one["state"] != "owed" or self.place is not None or self.deferred:
            return
        got = (recheck or one["recheck"])(None, one["fields"])
        if isinstance(got, str):
            one["state"] = "unsent"
            return
        text = got.text if isinstance(got, self.Fresh) else one["text"]
        one["state"] = "posted"
        self.posted.append((key, one["to"][0], text))

    def tell(self, module, name, key, to, text, **kwargs):
        from types import SimpleNamespace

        key = tuple(key)
        if key not in self.told:
            self.told[key] = {"module": module, "name": name, "to": list(to), "text": text,
                              "kwargs": kwargs, "fields": kwargs.get("fields"),
                              "recheck": kwargs.get("recheck"), "state": "owed"}
        self._try(key)
        return SimpleNamespace(state=self.told[key]["state"], key=key)

    def retry_told(self, module, *, prefix=None, recheck=None, hold_s=0.0):
        for key in list(self.told):
            if prefix is None or key[:len(prefix)] == tuple(prefix):
                self._try(key, recheck)
        return ()


def released(teller, *items) -> None:
    """Release `items` of the kit's round by quiet: handed over at 1, quiet since."""
    for message_id, item, by in items:
        sent(message_id, asks=[f"{ROUND}:{item}"], on=ROUND, by=by)
        teller.hand(message_id, 1)
    teller.minute = 1 + QUIET
    assert passed(teller)


def test_each_putter_is_told_once_as_held_mail_that_asks_nothing(switched):
    teller = Teller()
    released(teller, ("6300", "Q1", "first-agent"), ("6301", "Q2", "second-agent"),
             ("6302", "Q3", "first-agent"))

    rows = app_holds.send_owed(comms=teller)

    assert sorted(row["putter"] for row in rows) == ["first-agent", "second-agent"]
    assert sorted((to, text.count(ROUND)) for _key, to, text in teller.posted) == [
        ("first-agent", 2), ("second-agent", 1)]
    for key, entry in teller.told.items():
        assert key[0] == app_holds.TELL_KEY and entry["module"] == entry["name"] == "rounds"
        kwargs = entry["kwargs"]
        assert kwargs["held"] is True and kwargs["steer"] is False
        assert kwargs["retry_reserved"] is True and kwargs["expires"] == "never"
        assert not {"replies_until", "heads_up"} & set(kwargs)
    text = next(text for _key, to, text in teller.posted if to == "second-agent")
    assert f"{ROUND}:Q2" in text and "still open" in text and "quiet for 45 minutes" in text
    assert "?" not in text and "takes no reply" in text
    assert app_holds.send_owed(comms=teller) == []
    assert len(teller.posted) == 2


def test_two_putters_of_one_question_each_get_it_once(switched):
    teller = Teller()
    sent("6310", asks=[f"{ROUND}:Q1"], on=ROUND, by="first-agent")
    sent("6311", asks=[f"{ROUND}:Q1"], on=ROUND, by="second-agent")
    teller.hand("6310", 1)
    teller.minute = 1 + QUIET
    passed(teller)

    app_holds.send_owed(comms=teller)

    assert sorted((to, text.count(f"{ROUND}:Q1")) for _key, to, text in teller.posted) == [
        ("first-agent", 1), ("second-agent", 1)]


@pytest.mark.parametrize("place", ["inside", "unplaced"])
def test_inside_a_session_nothing_is_tried_and_the_message_stays_owed(switched, place):
    teller = Teller(place=place)
    released(teller, ("6320", "Q1", "first-agent"))

    assert app_holds.send_owed(comms=teller) == []
    assert teller.told == {} and len(app_holds.owed(app_holds.read_journal())) == 1

    teller.place = None
    assert len(app_holds.send_owed(comms=teller)) == 1
    assert [to for _key, to, _text in teller.posted] == ["first-agent"]


def test_a_release_at_a_put_inside_the_session_is_sent_later_once(counted, monkeypatch):
    teller = Teller(place="inside")
    monkeypatch.setattr(app_holds, "comms_api", lambda: teller)
    for message_id, item in (("6330", "Q1"), ("6331", "Q2")):
        sent(message_id, asks=[f"{ROUND}:{item}"], on=ROUND)
        teller.hand(message_id, int(message_id) - 6329)
    teller.call(5, 6)
    sent("6332", asks=[f"{ROUND}:Q3"], on=ROUND)
    wait_for_sender()

    assert [row["reason"] for row in app_holds.read_journal()] == [app_holds.COUNT]
    assert teller.told == {}
    teller.place = None
    call = {"identity": APP, "tool": "agents", "request": "r7", "start": 420.0,
            "end": 480.0, "seq": 8}
    asks.PROVIDER.completed(call)
    asks.PROVIDER.completed(call)
    wait_for_sender()
    assert [to for _key, to, _text in teller.posted] == [SENDER]


def test_the_message_is_read_afresh_and_an_empty_one_is_never_sent(switched):
    teller = Teller(place="inside")
    released(teller, ("6340", "Q1", "first-agent"), ("6341", "Q2", "first-agent"),
             ("6342", "Q3", "second-agent"))
    answering.mark_answered(ROUND, "Q1", record="comms:55", by="comms", comms=None)
    ruling.rule(ROUND, item="Q3", text="Never.", said="the operator's words",
                record="comms:56", by="atlas-lead")
    teller.place = None

    rows = app_holds.send_owed(comms=teller)

    states_by_putter = {row["putter"]: row["state"] for row in rows}
    assert states_by_putter == {"first-agent": "posted", "second-agent": "nothing-left"}
    ((_key, to, text),) = teller.posted
    assert to == "first-agent" and f"{ROUND}:Q2" in text and f"{ROUND}:Q1" not in text


def test_a_question_put_again_since_is_left_out_of_the_try(switched):
    teller = Teller(place="inside")
    released(teller, ("6350", "Q1", "first-agent"), ("6351", "Q2", "first-agent"))
    teller.place = None
    teller.deferred = True
    app_holds.send_owed(comms=teller)
    assert teller.posted == []
    sent("6352", asks=[f"{ROUND}:Q1"], on=ROUND, by="other-agent")

    teller.deferred = False
    app_holds.send_owed(comms=teller)

    ((_key, _to, text),) = teller.posted
    assert f"{ROUND}:Q2" in text and f"{ROUND}:Q1" not in text


def test_with_every_switch_off_nothing_is_sent(rounds, write_config):
    switch(write_config)
    teller = Teller(place="inside")
    released(teller, ("6360", "Q1", "first-agent"))
    write_config("")
    teller.place = None

    assert app_holds.send_owed(comms=teller) == []
    assert teller.told == {}


def test_an_older_comms_sends_nothing_and_keeps_it_owed(switched):
    teller = Teller(place="inside")
    released(teller, ("6370", "Q1", "first-agent"))

    from types import SimpleNamespace

    older = SimpleNamespace(tell=teller.tell, retry_told=teller.retry_told)
    assert app_holds.send_owed(comms=older) == []
    assert app_holds.send_owed(comms=None) == []
    assert len(app_holds.owed(app_holds.read_journal())) == 1


def test_a_set_aside_tells_each_putter_once_for_the_call(rounds, write_config):
    write_config("[asking]\nset_aside = true\n")
    teller = Teller()
    sent("6380", asks=[f"{ROUND}:Q1"], on=ROUND, by="first-agent")
    sent("6381", asks=[f"{ROUND}:Q2"], on=ROUND, by="first-agent")

    app_holds.set_aside([(ROUND, "Q1", "skip"), (ROUND, "Q2", "skip")], record="r",
                        comms=teller)
    app_holds.send_owed(comms=teller)

    ((_key, to, text),) = teller.posted
    assert to == "first-agent" and "the operator set them aside" in text
    assert f"{ROUND}:Q1" in text and f"{ROUND}:Q2" in text


# -- what a row holds is worked out under the record's lock -------------------------------

def test_an_overlapping_cut_tells_no_putter_twice(switched):
    sent("6400", asks=[f"{ROUND}:Q1"], on=ROUND, by="first-agent")
    (first,) = holds().values()
    sent("6401", asks=[f"{ROUND}:Q1"], on=ROUND, by="second-agent")
    (both,) = holds().values()
    # Two passes read the record at different moments: one saw the first put alone,
    # the other both. The first commits, then the second.
    found = app_holds.read(APPS)
    app_holds.append([app_holds._row(app_holds.COUNT, APP, [first], found=found)],
                     wanted=app_holds._still_wanted)
    (row,) = app_holds.append([app_holds._row(app_holds.COUNT, APP, [both], found=found)],
                              wanted=app_holds._still_wanted)

    assert row["putters"] == {"second-agent": [f"{ROUND}:Q1"]}
    assert row["items"][0]["ends"] == {APP: [both.puts[1].key]}
    teller = Teller()
    app_holds.send_owed(comms=teller)
    assert sorted(to for _key, to, _text in teller.posted) == ["first-agent", "second-agent"]


def test_a_cut_whose_puts_are_all_let_go_is_not_written(switched):
    sent("6405", asks=[f"{ROUND}:Q1"], on=ROUND, by="first-agent")
    (hold,) = holds().values()
    app_holds.append([app_holds._row(app_holds.COUNT, APP, [hold])])

    assert app_holds.append([app_holds._row(app_holds.QUIET, APP, [hold], spell_id="s")],
                            wanted=app_holds._still_wanted) == []
    assert len(app_holds.read_journal()) == 1


def test_a_pass_with_a_stale_read_lets_go_only_what_is_still_held(switched, monkeypatch):
    for message_id, item in (("6410", "Q1"), ("6411", "Q2")):
        sent(message_id, asks=[f"{ROUND}:{item}"], on=ROUND, by="first-agent")
    chat = Chat()
    chat.hand("6410", 1)
    chat.hand("6411", 1)
    chat.minute = 1 + QUIET
    append = app_holds.append

    def meanwhile(rows, **kwargs):
        # Another pass lets go of Q1 between this pass's read and its lock.
        monkeypatch.setattr(app_holds, "append", append)
        append([app_holds._row(app_holds.QUIET, APP, [holds()[(f"{ROUND}:Q1", APP)]])])
        return append(rows, **kwargs)

    monkeypatch.setattr(app_holds, "append", meanwhile)
    (row,) = passed(chat)

    assert refs([row]) == [[f"{ROUND}:Q2"]]
    assert row["putters"] == {"first-agent": [f"{ROUND}:Q2"]}


def test_a_put_seen_after_its_spells_first_cut_goes_in_that_spell(switched):
    sent("6420", asks=[f"{ROUND}:Q1"], on=ROUND, by="first-agent")
    chat = Chat()
    chat.hand("6420", 1)
    # The second put's receipt names the spell, but its put is not yet read.
    chat.hand("6421", 2)
    chat.minute = 2 + QUIET
    (first,) = passed(chat)
    assert refs([first]) == [[f"{ROUND}:Q1"]] and first["spell"] == f"{APP}@2"

    sent("6421", asks=[f"{ROUND}:Q2"], on=ROUND, by="second-agent")
    (second,) = passed(chat)

    assert refs([second]) == [[f"{ROUND}:Q2"]] and second["spell"] == f"{APP}@2"
    assert holds() == {}
    assert passed(chat) == []
    teller = Teller(identities=APPS)
    app_holds.send_owed(comms=teller)
    assert sorted(to for _key, to, _text in teller.posted) == ["first-agent", "second-agent"]


def test_a_release_told_after_its_question_was_put_again_and_let_go_again(switched):
    teller = Teller()
    teller.deferred = True
    released(teller, ("6430", "Q1", "first-agent"), ("6431", "Q2", "first-agent"))
    app_holds.send_owed(comms=teller)
    # Put again after the release, and that later put let go too, before the first
    # message could go.
    sent("6432", asks=[f"{ROUND}:Q1"], on=ROUND, by="first-agent")
    app_holds.set_aside([(ROUND, "Q1", "skip")], record="r", comms=teller)
    app_holds.send_owed(comms=teller)
    teller.deferred = False

    app_holds.send_owed(comms=teller)

    texts = sorted(text for _key, _to, text in teller.posted)
    assert len(texts) == 2
    quiet = next(text for text in texts if "quiet" in text)
    aside = next(text for text in texts if "set them aside" in text)
    assert f"{ROUND}:Q2" in quiet and f"{ROUND}:Q1" not in quiet
    assert f"{ROUND}:Q1" in aside


def test_the_message_names_a_moved_question_as_it_is_now(switched):
    teller = Teller()
    teller.deferred = True
    released(teller, ("6440", "Q3", "first-agent"))
    app_holds.send_owed(comms=teller)
    moved = moving.move(PROJECT, f"{ROUND}:Q3", record="comms:21", by="atlas-lead")
    teller.deferred = False

    app_holds.send_owed(comms=teller)

    ((_key, _to, text),) = teller.posted
    assert f"{PROJECT}:{moved.id}" in text and f"{ROUND}:Q3" not in text


@pytest.mark.parametrize("alias", [0, 1, 2], ids=["first", "middle", "last"])
@pytest.mark.parametrize("cut", ["before-move", "after-move", "no-renewal"])
def test_a_notice_uses_the_whole_move_chain(switched, monkeypatch, alias, cut):
    teller = Teller()
    first = f"{ROUND}:Q3"
    # Put late in the first log so its event number exceeds the last log's put.
    for message in range(6550, 6560):
        sent(str(message), asks=[first], on=ROUND)
    if cut == "before-move":
        (old,) = app_holds.set_aside([(ROUND, "Q3", "skip")], record="first-cut",
                                    comms=teller).rows
    moved = moving.move(PROJECT, first, record="comms:21", by="atlas-lead")
    middle = f"{PROJECT}:{moved.id}"
    adopted = moving.adopt(OTHER, moved.id, record="comms:22", blocks="all", by="tax-lead")
    last = f"{OTHER}:{adopted.id}"
    if cut != "before-move":
        (old,) = app_holds.set_aside([(OTHER, adopted.id, "skip")], record="first-cut",
                                    comms=teller).rows
    if cut != "no-renewal":
        sent("6560", asks=[last], on=OTHER, by="second-agent")
        assert events(OTHER, asks.PUT)[-1]["n"] < events(ROUND, asks.PUT)[-1]["n"]
        if cut == "after-move":
            app_holds.set_aside([(OTHER, adopted.id, "skip again")], record="second-cut",
                                comms=teller)

    ref = (first, middle, last)[alias]
    # The same cut may be read under any ref in the chain.
    item = {**old["items"][0], "ref": ref}
    old = {**old, "items": [item], "putters": {SENDER: [ref]}}
    journal = app_holds.read_journal

    def read_journal(**kwargs):
        return [old if row["batch"] == old["batch"] and row["event"] == app_holds.RELEASE
                else row for row in journal(**kwargs)]

    monkeypatch.setattr(app_holds, "read_journal", read_journal)
    app_holds.send_owed(comms=teller)
    app_holds.send_owed(comms=teller)

    texts = [text for _key, to, text in teller.posted if to == SENDER]
    if cut == "no-renewal":
        (text,) = texts
        assert last in text and first not in text and middle not in text
    else:
        assert texts == []


def test_a_move_cycle_has_no_open_destination(switched):
    first = f"{ROUND}:Q3"
    sent("6561", asks=[first], on=ROUND)
    moved = moving.move(PROJECT, first, record="comms:21", by="atlas-lead")
    path = log.project_log(folders.home(PROJECT).rounds_dir)
    log.append(path, "question.changed", {"id": moved.id, "state": "moved",
                                          "moved_to": first}, by="atlas-lead")

    found = app_holds.read(APPS)

    assert not found.holds
    assert not found.puts


def test_a_put_off_the_recorded_move_chain_is_not_a_put_of_its_destination(switched):
    sent("6562", asks=[f"{ROUND}:Q3"], on=ROUND)
    sent("6563", asks=[f"{OTHER}:Q1"], on=OTHER)
    moved = moving.move(PROJECT, f"{ROUND}:Q3", record="comms:21", by="atlas-lead")
    path = log.round_log(folders.home(PROJECT).round_dir(OTHER.partition("/")[2]))
    log.append(path, "question.changed", {"id": "Q1", "state": "moved",
                                          "moved_to": moved.id}, by="atlas-lead")

    (hold,) = app_holds.read(APPS).holds.values()

    assert hold.ref == f"{PROJECT}:{moved.id}"
    assert [put.message for put in hold.puts] == ["6562"]


# -- the record's own line --------------------------------------------------------------

def test_a_torn_last_line_is_closed_before_the_next_row(switched):
    target = app_holds.journal_file()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b'{"event": "release", "reason": "count", "items": [{"re')

    (row,) = app_holds.append([{"event": app_holds.TOLD, "batch": "b", "putter": "p"}])

    assert app_holds.read_journal() == [row]


def test_a_row_that_cant_be_read_back_is_not_reported_saved(switched, monkeypatch):
    from moxi import files

    from moxi_rounds.errors import RoundsError

    sent("6450", asks=[f"{ROUND}:Q1"], on=ROUND)
    monkeypatch.setattr(files, "append_record", lambda *_a, **_k: None)

    with pytest.raises(RoundsError, match="can't be read back"):
        app_holds.set_aside([(ROUND, "Q1", "skip")], record="r", comms=Chat())


# -- one delivery, one put -------------------------------------------------------------

def test_a_put_by_ref_run_again_writes_no_second_put(rounds):
    plan = asks.prepare(request(asks=[f"{ROUND}:Q1"], on=ROUND, to=[APP]))["plan"]

    first = asks.record(plan, "6460")
    again = asks.record(plan, "6460")

    assert first["lines"] == again["lines"]
    assert [one["record"] for one in events(ROUND, asks.PUT)] == ["comms:6460"]


def test_a_put_run_again_after_its_release_holds_nothing_again(rounds):
    plan = asks.prepare(request(asks=[f"{ROUND}:Q1"], on=ROUND, to=[APP]))["plan"]
    asks.record(plan, "6461")
    release(holds()[(f"{ROUND}:Q1", APP)])

    asks.record(plan, "6461")
    new = asks.prepare(request(ask=["Is the export signed?"], on=ROUND, to=[APP]))["plan"]
    asks.record(new, "6462")
    release(holds()[(f"{ROUND}:Q4", APP)])
    asks.record(new, "6462")

    assert holds() == {}


@pytest.mark.parametrize("road", ["by-ref", "new"])
def test_two_records_of_one_delivery_at_once_write_one_put(rounds, monkeypatch, road):
    from moxi_rounds import write

    plan = asks.prepare(request(**({"asks": [f"{ROUND}:Q1"]} if road == "by-ref" else
                                   {"ask": ["Is the export signed?"]}),
                                on=ROUND, to=[APP]))["plan"]
    path = log.round_log(folders.home(PROJECT).round_dir("billing-export"))
    record = write.record

    def other_first(*args, **kwargs):
        # Another process records the same delivery after this one looked and before
        # it takes the log's lock.
        monkeypatch.setattr(write, "record", record)
        if road == "new":
            log.append(path, "question.asked", {
                "id": "Q4", "text": "Is the export signed?", "from": "comms:6463",
                "blocks": "none", "state": "open", "asked_by": SENDER,
                "asked_at": log.stamp()}, by=SENDER)
        log.append(path, asks.PUT, {"id": "Q1" if road == "by-ref" else "Q4",
                                    "record": "comms:6463", "to": [APP]}, by=SENDER)
        return record(*args, **kwargs)

    monkeypatch.setattr(write, "record", other_first)
    asks.record(plan, "6463")

    assert [(one["id"], one["record"]) for one in events(ROUND, asks.PUT)
            if one["record"] == "comms:6463"] == [("Q1" if road == "by-ref" else "Q4",
                                                   "comms:6463")]
    assert [one["id"] for one in events(ROUND, "question.asked")].count("Q4") == (
        0 if road == "by-ref" else 1)


def test_a_new_question_and_its_put_are_one_write_that_reads_no_log_again(
        rounds, monkeypatch):
    from pathlib import Path

    from moxi_rounds import write

    writes, reads = [], []
    record, read_bytes = write.record, Path.read_bytes

    def counted(*args, **kwargs):
        writes.append(kwargs.get("by"))
        return record(*args, **kwargs)

    def read(self):
        import sys

        if sys._getframe(1).f_code.co_filename == asks.__file__:
            reads.append(self)
        return read_bytes(self)

    plan = asks.prepare(request(ask=["Is the export signed?", "Is it sent?"], on=ROUND,
                                to=[APP]))["plan"]
    monkeypatch.setattr(write, "record", counted)
    monkeypatch.setattr(Path, "read_bytes", read)
    asks.record(plan, "6465")

    assert len(writes) == 2 and reads == []
    assert [one["id"] for one in events(ROUND, asks.PUT)] == ["Q4", "Q5"]


# -- nothing waits for a message --------------------------------------------------------

def test_a_drain_takes_what_fits_in_its_time_and_leaves_the_rest_owed(switched):
    teller = Teller()
    released(teller, ("6470", "Q1", "first-agent"), ("6471", "Q2", "second-agent"))

    assert app_holds.send_owed(comms=teller, budget_s=0.0) == []
    assert teller.told == {} and len(app_holds.owed(app_holds.read_journal())) == 2
    assert len(app_holds.send_owed(comms=teller)) == 2


def test_a_retry_backlog_stops_at_the_drain_deadline_and_the_timer_clears_it(
        switched, monkeypatch):
    teller = Teller()
    teller.deferred = True
    released(teller, *((str(n), "Q1", f"asker-{n}") for n in range(6570, 6576)))
    app_holds.send_owed(comms=teller)
    assert len(teller.told) == 6 and not teller.posted
    teller.deferred = False
    clock = [0.0]
    monkeypatch.setattr(app_holds, "time", SimpleNamespace(
        monotonic=lambda: clock[0], time=app_holds.time.time))
    try_key = teller._try

    def takes_time(key, recheck=None):
        before = len(teller.posted)
        try_key(key, recheck)
        if len(teller.posted) != before:
            clock[0] += 1.0

    monkeypatch.setattr(teller, "_try", takes_time)
    app_holds.send_owed(comms=teller, budget_s=2.0)

    assert len(teller.posted) == 2
    assert sum(one["state"] == "owed" for one in teller.told.values()) == 4

    notice_timer._app_holds(settings=own_settings(), env=None, comms=teller)

    assert len(teller.posted) == 6
    assert all(one["state"] == "posted" for one in teller.told.values())


@pytest.mark.parametrize("road", ["put", "call"])
def test_a_put_and_completed_call_return_while_the_sender_is_in_comms(
        counted, monkeypatch, road):
    teller = Teller()
    monkeypatch.setattr(app_holds, "comms_api", lambda: teller)
    sent("6580", asks=[f"{ROUND}:Q1"], on=ROUND)
    sent("6581", asks=[f"{ROUND}:Q2"], on=ROUND, by="second-agent")
    teller.hand("6580", 1)
    teller.call(2, 3)
    if road == "call":
        app_holds.set_aside([(ROUND, "Q1", "skip")], record="first-cut", comms=teller)
    entered, resume = threading.Event(), threading.Event()
    send_threads = []
    tell = teller.tell

    def slow(*args, **kwargs):
        send_threads.append(threading.current_thread())
        entered.set()
        assert resume.wait(PROC_WAIT_S)
        return tell(*args, **kwargs)

    def start():
        if road == "put":
            assert sent("6582", asks=[f"{ROUND}:Q3"], on=ROUND)["failed"] is None
        else:
            asks.PROVIDER.completed({})

    monkeypatch.setattr(teller, "tell", slow)
    with ThreadPoolExecutor(max_workers=1) as pool:
        finished = pool.submit(start)
        try:
            assert entered.wait(PROC_WAIT_S)
            finished.result(timeout=PROC_WAIT_S / 2)
            assert teller.posted == []

            # A later request arrives after the sender read its first batch.
            app_holds.set_aside([(ROUND, "Q2", "skip")], record="second-cut", comms=teller)
            pool.submit(asks.PROVIDER.completed, {}).result(timeout=PROC_WAIT_S / 2)
            assert len(send_threads) == 1
        finally:
            resume.set()
    wait_for_sender()

    assert [to for _key, to, _text in teller.posted] == [SENDER, "second-agent"]
    assert len(send_threads) == 2 and send_threads[0] is send_threads[1]


def test_a_record_it_cant_lock_in_time_leaves_the_work_for_the_next(counted, monkeypatch):
    chat = Teller()
    monkeypatch.setattr(app_holds, "comms_api", lambda: chat)
    monkeypatch.setattr(app_holds, "LOCK_SHORT_S", 0.05)
    for message_id, item in (("6480", "Q1"), ("6481", "Q2")):
        sent(message_id, asks=[f"{ROUND}:{item}"], on=ROUND)
        chat.hand(message_id, int(message_id) - 6479)
    chat.call(5, 6)
    call = {"identity": APP, "tool": "agents", "request": "r5", "start": 300.0,
            "end": 360.0, "seq": 6}

    with app_holds._APPENDING:
        answer = sent("6482", asks=[f"{ROUND}:Q3"], on=ROUND)
        assert asks.PROVIDER.completed(call) is None
        with pytest.raises(app_holds.Locked):
            app_holds.set_aside([(ROUND, "Q3", "skip")], record="r", comms=chat,
                                timeout_s=0.05)
    assert answer["failed"] is None and app_holds.read_journal() == []

    asks.PROVIDER.completed(call)
    wait_for_sender()
    assert [row["reason"] for row in app_holds.read_journal()
            if row["event"] == app_holds.RELEASE] == [app_holds.COUNT]
    assert [to for _key, to, _text in chat.posted] == [SENDER]


def test_with_all_three_settings_off_nothing_is_let_go_told_or_taken(rounds, write_config):
    teller = Teller()
    for message_id, item in (("6490", "Q1"), ("6491", "Q2")):
        sent(message_id, asks=[f"{ROUND}:{item}"], on=ROUND)
        teller.hand(message_id, 1)
    teller.call(2, 3)
    teller.minute = 900

    for at in (app_holds.AT_PASS, app_holds.AT_CALL, app_holds.AT_PUT):
        assert passed(teller, at) == []
    assert app_holds.send_owed(comms=teller) == [] and teller.told == {}
    from moxi_rounds import settings as own

    assert not app_holds.set_aside_on(own.load())
    assert app_holds.read_journal() == [] and len(holds()) == 2


# -- comms' own teller, its last sending seam stubbed ------------------------------------

class RealComms:
    """comms' API at its interface, with the chat's record kept by hand (`Chat`): its
    real teller, keys and recheck, and where this process stands its own."""

    def __init__(self, api, chat):
        self._api = api
        self.chat = chat

    def __getattr__(self, name):
        return getattr(self._api, name)

    def chat_activity(self, ids=()):
        return self.chat.chat_activity(ids)

    def session_place(self):
        return None


@pytest.fixture
def real(switched, monkeypatch):
    """comms' real teller with its last seam, the send itself, kept by the test: each
    send's `(to, text, keywords)` is recorded, and answered by `outcome(name)`."""
    from moxi import modules

    if not modules.available("comms"):
        pytest.skip("comms is not installed")
    teller = pytest.importorskip("moxi_comms.teller")
    api = app_holds.comms_api()
    assert api is not None
    sends: list[tuple[tuple, str, dict]] = []
    outcomes: dict[str, str] = {}

    def send(_module, _name, to, text, **kwargs):
        sends.append((tuple(to), text, kwargs))
        found = outcomes.get(to[0], "held-cold")
        if found == "offline":
            return api.SendResult("offline", refusal=api.Refusal("offline", "comms is down"))
        if found == "unknown":
            return api.SendResult("refused",
                                  refusal=api.Refusal("unknown-name", "no such name"))
        return api.SendResult("sent", message_id=f"m{len(sends)}",
                              recipients=tuple(api.Recipient(one, found) for one in to))

    monkeypatch.setattr(teller, "_send_as", send)
    monkeypatch.setattr(teller, "_session_place", lambda: None)
    monkeypatch.setattr(teller, "_queue_owner", lambda: "")
    clock = [teller._clock()]
    monkeypatch.setattr(teller, "_clock", lambda: clock[0])
    comms = RealComms(api, Chat())
    return SimpleNamespace(comms=comms, sends=sends, outcomes=outcomes, api=api,
                           clock=clock)


def real_release(real, *items) -> None:
    for message_id, item, by in items:
        sent(message_id, asks=[f"{ROUND}:{item}"], on=ROUND, by=by)
        real.comms.chat.hand(message_id, 1)
    real.comms.chat.minute = 1 + QUIET
    assert passed(real.comms)


def test_the_teller_takes_it_as_held_mail_that_never_expires(real):
    real.outcomes.update({"cold-agent": "held-cold", "unbound-agent": "unbound"})
    real_release(real, ("6500", "Q1", "cold-agent"), ("6501", "Q2", "unbound-agent"))

    rows = app_holds.send_owed(comms=real.comms)

    assert sorted((row["putter"], row["state"]) for row in rows) == [
        ("cold-agent", "sent"), ("unbound-agent", "sent")]
    assert sorted(to for to, _text, _kw in real.sends) == [("cold-agent",),
                                                          ("unbound-agent",)]
    for _to, _text, kwargs in real.sends:
        assert kwargs["held"] is True and kwargs["interrupt"] is False
        assert kwargs["expires"] == "never" and kwargs.get("replies_until") is None
    (key,) = {one.key[:1] for one in real.api.told_records("rounds")
              if one.key[0] == app_holds.TELL_KEY}
    assert key == (app_holds.TELL_KEY,)


def test_an_unknown_name_is_recorded_unsent_and_never_sent_again(real):
    real.outcomes["gone-agent"] = "unknown"
    real_release(real, ("6510", "Q1", "gone-agent"))

    (row,) = app_holds.send_owed(comms=real.comms)
    app_holds.send_owed(comms=real.comms)

    assert row["state"] != "sent" and len(real.sends) == 1


def test_a_message_posted_before_its_told_row_is_not_posted_again(real, monkeypatch):
    real_release(real, ("6520", "Q1", "first-agent"))
    append = app_holds.append

    def died(rows, **kwargs):
        if not callable(rows) and any(row.get("event") == app_holds.TOLD for row in rows):
            raise app_holds.Locked(app_holds.journal_file(), None, 0.0)
        return append(rows, **kwargs)

    monkeypatch.setattr(app_holds, "append", died)
    assert app_holds.send_owed(comms=real.comms) == []
    assert len(app_holds.owed(app_holds.read_journal())) == 1
    monkeypatch.setattr(app_holds, "append", append)

    (row,) = app_holds.send_owed(comms=real.comms)

    assert len(real.sends) == 1 and row["putter"] == "first-agent"
    assert app_holds.owed(app_holds.read_journal()) == []


def test_the_teller_reads_the_questions_afresh_before_its_retry(real):
    real.outcomes["first-agent"] = "offline"
    real_release(real, ("6530", "Q1", "first-agent"), ("6531", "Q2", "first-agent"))
    app_holds.send_owed(comms=real.comms)
    answering.mark_answered(ROUND, "Q1", record="comms:55", by="comms", comms=None)
    real.outcomes["first-agent"] = "held-cold"
    real.clock[0] += 300.0

    real.api.retry_told("rounds", prefix=(app_holds.TELL_KEY,),
                        recheck=app_holds._recheck(own_settings(), None, real.api))

    assert len(real.sends) >= 2
    *_tries, (to, text, _kwargs) = real.sends
    assert to == ("first-agent",) and f"{ROUND}:Q2" in text and f"{ROUND}:Q1" not in text


def test_the_real_teller_leaves_its_next_retry_owed_when_the_drain_runs_out(
        real, monkeypatch):
    teller = pytest.importorskip("moxi_comms.teller")
    real.outcomes.update({"first-agent": "offline", "second-agent": "offline"})
    real_release(real, ("6590", "Q1", "first-agent"), ("6591", "Q2", "second-agent"))
    app_holds.send_owed(comms=real.comms)
    before = len(real.sends)
    real.clock[0] += 300.0
    real.outcomes.clear()
    clock = [0.0]
    monkeypatch.setattr(app_holds, "time", SimpleNamespace(
        monotonic=lambda: clock[0], time=app_holds.time.time))
    send = teller._send_as

    def takes_time(*args, **kwargs):
        result = send(*args, **kwargs)
        clock[0] += 1.0
        return result

    monkeypatch.setattr(teller, "_send_as", takes_time)
    app_holds.send_owed(comms=real.comms, budget_s=1.0)

    assert len(real.sends) == before + 1
    states = sorted(one.state for one in real.api.told_records("rounds")
                    if one.key[0] == app_holds.TELL_KEY)
    assert states == ["sent", "trying"]

    notice_timer._app_holds(settings=own_settings(), env=None, comms=real.comms)

    assert sorted(to for to, _text, _kwargs in real.sends[before:]) == [
        ("first-agent",), ("second-agent",)]


def own_settings():
    from moxi_rounds import settings as own

    return own.load()
