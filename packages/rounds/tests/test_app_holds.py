"""The questions a chat app holds: the puts that name their recipients, the hold each
makes for an app identity, and the record of the holds let go."""

from __future__ import annotations

import pytest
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
