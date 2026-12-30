"""The untimed row of a count of cloud sessions (`cloud_send.Sessions`): a row added with
the round and stage it holds a place for and no end. It counts in an add's limit, is kept
by every change that meant another row, is swept inside an add once its stage holds no
place, and a count with none, as a check's is, reads and is written as before."""

from __future__ import annotations

import json

import pytest

from moxi_rounds import cloud_place, cloud_send

WAIT_S = 1000.0
#: A kind of count only this file knows, so no check's file is read here by mistake.
PLACES = cloud_place.SendKind(
    word="placing", requested="placing.requested", sending="placing.sending",
    sent="placing.sent", table="cloud_placing", sessions_dir="cloud-placings",
    command="moxi rounds placing {name} {stage}", settings_of=lambda _s, _r: {},
    result_of=lambda _state, _stage, _request: None,
    read=lambda *_args, **_options: None)


@pytest.fixture
def clock(monkeypatch):
    """The count's wall clock, set by the test."""
    now = {"s": 1_000_000.0}
    monkeypatch.setattr(cloud_send, "_now", lambda: now["s"])
    return now


def placed(stage: str, name: str = "proj-a/r1") -> dict:
    return {"round": name, "stage": stage}


def count() -> cloud_send.Sessions:
    return cloud_send.Sessions("proj-a", kind=PLACES)


def test_an_untimed_row_holds_its_branch_and_when_it_was_added_and_no_end(clock):
    places = count()

    assert places.add("b/one", wait_s=WAIT_S, at_once=2, placed=placed("B1"))

    assert json.loads(places.file.read_text()) == {
        "b/one": {"added_s": clock["s"], "round": "proj-a/r1", "stage": "B1"}}
    clock["s"] += 10 * WAIT_S
    assert places.going() == ("b/one",)
    assert places.others("b/two", wait_s=WAIT_S) == 1


def test_untimed_rows_count_in_the_limit_of_an_add(clock):
    places = count()
    assert places.add("b/one", wait_s=WAIT_S, at_once=2, placed=placed("B1"))
    assert places.add("b/two", wait_s=WAIT_S, at_once=2)

    assert not places.add("b/three", wait_s=WAIT_S, at_once=2, placed=placed("B3"))
    assert not places.add("b/three", wait_s=WAIT_S, at_once=2)
    assert places.going() == ("b/one", "b/two")


def test_a_branch_s_own_untimed_row_is_taken_over_not_counted_again(clock):
    places = count()
    assert places.add("b/one", wait_s=WAIT_S, at_once=1, placed=placed("B1"))
    first = json.loads(places.file.read_text())["b/one"]
    clock["s"] += 60

    assert places.add("b/one", wait_s=WAIT_S, at_once=1, placed=placed("B1"))
    assert json.loads(places.file.read_text())["b/one"] == {**first, "added_s": clock["s"]}

    assert places.add("b/one", wait_s=WAIT_S, at_once=1)
    assert json.loads(places.file.read_text()) == {"b/one": clock["s"] + WAIT_S}


def test_every_change_that_meant_another_row_keeps_an_untimed_row(clock):
    places = count()
    assert places.add("b/kept", wait_s=WAIT_S, at_once=5, placed=placed("B1"))
    kept = json.loads(places.file.read_text())["b/kept"]
    assert places.add("b/timed", wait_s=10 * WAIT_S, at_once=5,
                      request={"round": "proj-a/r1", "stage": "B2", "n": 4})

    assert places.others("b/kept", wait_s=WAIT_S) == 1  # writes the long row down
    places.note_nothing_taken("away", after_s=60, wait_s=WAIT_S)
    assert places.nothing_taken(wait_s=30) is not None  # writes the note down
    places.remove("b/timed")
    places._drop_if_same("b/timed", 0.0, {})
    places.give_away(lambda _request: True, branch="b/new", at_once=1, wait_s=WAIT_S)

    assert json.loads(places.file.read_text())["b/kept"] == kept
    assert places.going() == ("b/kept",)
    places.remove("b/kept")
    assert places.going() == ()


def test_the_sweep_drops_an_old_row_whose_stage_holds_no_place(clock):
    places = count()
    assert places.add("b/old", wait_s=WAIT_S, at_once=1, placed=placed("B1"))
    asked = []

    def gone(row):
        asked.append(row)
        return True

    clock["s"] += cloud_send.UNTIMED_SWEEP_S - 1
    assert not places.add("b/new", wait_s=WAIT_S, at_once=1, placed=placed("B2"), gone=gone)
    assert asked == [], "a row added less than ten minutes ago is not asked about"

    clock["s"] += 1
    assert places.add("b/new", wait_s=WAIT_S, at_once=1, placed=placed("B2"), gone=gone)
    assert [one["stage"] for one in asked] == ["B1"]
    assert places.going() == ("b/new",)


def test_the_sweep_keeps_a_row_whose_stage_still_holds_its_place_or_can_t_be_read(clock):
    places = count()
    assert places.add("b/held", wait_s=WAIT_S, at_once=2, placed=placed("B1"))
    assert places.add("b/unread", wait_s=WAIT_S, at_once=2, placed=placed("B2"))
    clock["s"] += cloud_send.UNTIMED_SWEEP_S

    def gone(row):
        if row["stage"] == "B2":
            raise OSError("the log can't be read")
        return False

    assert not places.add("b/new", wait_s=WAIT_S, at_once=2, placed=placed("B3"), gone=gone)
    assert places.going() == ("b/held", "b/unread")


def test_the_sweep_drops_only_the_row_it_read(clock):
    """A row added again while its log is read is a new row, and stays."""
    places = count()
    assert places.add("b/old", wait_s=WAIT_S, at_once=1, placed=placed("B1"))
    clock["s"] += cloud_send.UNTIMED_SWEEP_S

    def gone(_row):
        clock["s"] += 5
        assert places.add("b/old", wait_s=WAIT_S, at_once=1, placed=placed("B1"))
        return True

    assert not places.add("b/new", wait_s=WAIT_S, at_once=1, placed=placed("B2"), gone=gone)
    assert json.loads(places.file.read_text())["b/old"]["added_s"] == clock["s"]


def test_a_check_s_count_with_no_untimed_row_reads_and_is_written_as_before(clock):
    checks = cloud_send.Sessions("proj-a")
    checks.file.parent.mkdir(parents=True, exist_ok=True)
    before = json.dumps({"check/a": clock["s"] + 50.0, "check/b": clock["s"] + 70.0,
                         f"{cloud_send.REQUEST_FOR}check/a": {
                             "round": "proj-a/r1", "stage": "B1", "n": 3, "mark": "m"},
                         cloud_send.TAKES_NOTHING: {"why": "away",
                                                    "until_s": clock["s"] + 40.0}}).encode()
    checks.file.write_bytes(before)
    places = count()

    assert places.add("b/one", wait_s=WAIT_S, at_once=2, placed=placed("B1"),
                      gone=lambda _row: True)
    assert checks.file.read_bytes() == before, "a build's add never touches a check's file"

    assert checks.others("check/a", wait_s=WAIT_S) == 1
    checks._drop_if_same("check/b", 0.0, {})
    assert checks.file.read_bytes() == before
    checks.note_nothing_taken("away", after_s=40.0, wait_s=WAIT_S)
    assert checks.file.read_bytes() == before, "the file is written byte for byte as it was"
