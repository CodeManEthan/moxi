"""The questions a chat app holds: the puts that name their recipients, the hold each
makes for an app identity, and the record of the holds let go."""

from __future__ import annotations

import threading

import pytest
from moxi_dev.testing import PROC_WAIT_S
from test_page_acts import (  # noqa: F401 -- the kit is a fixture
    PROJECT, ROUND, kit)
from test_page_answers import OTHER, rounds  # noqa: F401 -- the fixtures

from moxi_rounds import (answering, app_holds, asks, folders, log, moving, ruling)
from moxi_rounds import state as states

SENDER = "asker-1"
APP = "claude-app"
OTHER_APP = "call-app"
APPS = (APP, OTHER_APP)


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

    plan = asks.prepare(request(ask=["Is the export signed?"], on=ROUND, to=[APP]))["plan"]

    def locked(*_args, **_kwargs):
        raise Locked("the round's lock", "another act", 5.0)

    monkeypatch.setattr(asks, "put", locked)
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


def test_a_spell_lets_go_once_though_passes_overlap_or_run_again(switched):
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
