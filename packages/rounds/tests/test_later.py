"""The put-off list: its items and their events, the reader of a wait, the command, and
the look that brings an item back."""

from __future__ import annotations

import pytest

from moxi_rounds import events, index, later, log
from moxi_rounds import state as states

PROJ = "proj-a"
T0 = "2026-05-01T09:00:00Z"
T1 = "2026-05-02T09:00:00Z"
T2 = "2026-05-03T09:00:00Z"
HERE = "box-a"
THERE = "box-b"


def event(n, kind, at=T0, by="scout", **fields):
    return {"v": 1, "n": n, "at": at, "actor": by, "type": kind, **fields}


def added(n=1, item_id="D1", **more):
    fields = {"id": item_id, "text": "tidy the cache reader", "until": ["proj-a/x:B3"],
              "round": "proj-a/y", "machine": HERE, **more}
    return event(n, later.ADDED, **fields)


# -- the record --------------------------------------------------------------------------

def test_each_event_passes_the_check_with_its_required_fields():
    events.check(later.ADDED, {"id": "D1", "text": "t", "until": ["3d"], "machine": HERE})
    events.check(later.UNREAD, {"id": "D1", "wait": "proj-a/x:B3", "read": False})
    events.check(later.DUE, {"id": "D1", "why": later.COME})
    events.check(later.TAKEN, {"id": "D1", "machine": THERE})
    events.check(later.TELLING, {"key": "k", "to": "lead-a", "text": "t", "machine": HERE,
                                 "items": [{"id": "D1", "told": later.TOLD_DUE}]})
    events.check(later.TOLD, {"key": "k", "outcome": "sent"})
    events.check(later.WAITS, {"id": "D1", "until": ["3d"], "machine": HERE})
    events.check(later.ENDED, {"id": "D1", "how": later.DONE})
    assert set(later.TYPES) <= set(events.TYPES)


def test_an_added_item_waits_with_what_it_was_given():
    listing = later.fold([added(owner="kestrel", record="comms:9")])
    item = listing.find("D1")
    assert item.state == later.WAITING
    assert item.until == ("proj-a/x:B3",)
    assert (item.round, item.owner, item.by, item.machine, item.record) == (
        "proj-a/y", "kestrel", "scout", HERE, "comms:9")
    assert item.waits_at == T0
    assert listing.next_id() == "D2"


def test_an_id_is_never_given_twice_and_the_count_goes_past_ended_ones():
    listing = later.fold([added(1, "D1"), added(2, "D1", text="again"), added(3, "D2"),
                          event(4, later.ENDED, id="D2", how=later.REMOVED, reason="r")])
    assert [one.id for one in listing.items] == ["D1", "D2"]
    assert listing.find("D1").text == "tidy the cache reader"
    assert listing.next_id() == "D3"
    assert [one.id for one in listing.open()] == ["D1"]


def test_due_then_ended_and_nothing_after_the_end_changes_it():
    listing = later.fold([
        added(), event(2, later.DUE, T1, id="D1", why=later.COME, reason="B3 finished"),
        event(3, later.ENDED, T2, id="D1", how=later.DONE, record="proj-a/y:B9"),
        event(4, later.WAITS, T2, id="D1", until=["3d"], machine=THERE)])
    item = listing.find("D1")
    assert item.state == later.ENDED_STATE
    assert (item.due_at, item.why, item.reason) == (T1, later.COME, "B3 finished")
    assert (item.ended.how, item.ended.record, item.ended.at) == (
        later.DONE, "proj-a/y:B9", T2)
    assert item.until == ("proj-a/x:B3",)


def test_a_second_due_keeps_the_first():
    listing = later.fold([added(), event(2, later.DUE, T1, id="D1", why=later.COME),
                          event(3, later.DUE, T2, id="D1", why=later.NEVER)])
    assert (listing.find("D1").due_at, listing.find("D1").why) == (T1, later.COME)


def test_unread_keeps_the_first_time_until_the_wait_reads_again():
    listing = later.fold([
        added(), event(2, later.UNREAD, T1, id="D1", wait="proj-a/x:B3", read=False),
        event(3, later.UNREAD, T2, id="D1", wait="proj-a/x:B3", read=False)])
    assert listing.find("D1").unread == {"proj-a/x:B3": T1}
    again = later.fold([
        added(), event(2, later.UNREAD, T1, id="D1", wait="proj-a/x:B3", read=False),
        event(3, later.UNREAD, T2, id="D1", wait="proj-a/x:B3", read=True)])
    assert again.find("D1").unread == {}


def telling(n, key, to="lead-a", ids=("D1",), told=later.TOLD_DUE, machine=HERE, at=T1):
    return event(n, later.TELLING, at, key=key, to=to, text="the message",
                 items=[{"id": one, "told": told} for one in ids], machine=machine)


def test_a_delivered_telling_says_what_was_told_and_a_passing_one_moves_the_name():
    listing = later.fold([
        added(), added(2, "D2"), event(3, later.DUE, T1, id="D1", why=later.COME),
        event(4, later.DUE, T1, id="D2", why=later.COME),
        telling(5, "k1", to="agent-7", ids=("D1", "D2")),
        event(6, later.TOLD, T1, key="k1", outcome="never-bound", passes=True),
        telling(7, "k2", ids=("D1", "D2")),
        event(8, later.TOLD, T2, key="k2", outcome="sent")])
    for item_id in ("D1", "D2"):
        item = listing.find(item_id)
        assert item.passed == ("agent-7",)
        assert item.was_told(later.TOLD_DUE)
        assert [one.outcome for one in item.tellings] == ["never-bound", "sent"]
        assert item.open_telling() is None


def test_a_telling_with_no_told_is_open_and_a_second_told_changes_nothing():
    listing = later.fold([added(), event(2, later.DUE, T1, id="D1", why=later.COME),
                          telling(3, "k1")])
    assert listing.find("D1").open_telling().key == "k1"
    assert not listing.find("D1").was_told(later.TOLD_DUE)
    ended = later.fold([added(), event(2, later.DUE, T1, id="D1", why=later.COME),
                        telling(3, "k1"),
                        event(4, later.TOLD, T1, key="k1", outcome="credential"),
                        event(5, later.TOLD, T2, key="k1", outcome="sent")])
    assert ended.find("D1").tellings[0].outcome == "credential"
    assert not ended.find("D1").was_told(later.TOLD_DUE)


def test_waiting_again_starts_its_messages_over_and_moves_it_to_that_machine():
    listing = later.fold([
        added(), event(2, later.DUE, T1, id="D1", why=later.COME),
        event(3, later.TAKEN, T1, id="D1", machine=THERE), telling(4, "k1", machine=THERE),
        event(5, later.TOLD, T1, key="k1", outcome="sent"),
        event(6, later.WAITS, T2, id="D1", until=["2026-06-01T00:00:00Z"], machine=THERE)])
    item = listing.find("D1")
    assert item.state == later.WAITING
    assert (item.until, item.waits_at, item.machine) == (
        ("2026-06-01T00:00:00Z",), T2, THERE)
    assert (item.tellings, item.told, item.passed, item.taken_by) == ((), (), (), None)


def test_a_take_over_is_read_only_of_a_due_item_and_names_who_acts():
    listing = later.fold([added(), event(2, later.TAKEN, T1, id="D1", machine=THERE)])
    assert listing.find("D1").taken_by is None
    listing = later.fold([added(), event(2, later.DUE, T1, id="D1", why=later.COME),
                          event(3, later.TAKEN, T1, id="D1", machine=THERE)])
    assert listing.find("D1").acting_machine == THERE


def test_an_event_of_another_kind_or_no_item_changes_nothing():
    listing = later.fold([added(), event(2, "fix.added", name="x"),
                          event(3, later.DUE, id="D9", why=later.COME),
                          event(4, later.ENDED, id="D1", how="vanished")])
    assert listing.find("D1").state == later.WAITING


def test_a_projects_log_folds_with_the_types_kept(tmp_path):
    path = log.project_log(tmp_path)
    log.append(path, later.ADDED, {"id": "D1", "text": "t", "until": ["3d"],
                                    "machine": HERE}, by="scout")
    folded = states.fold(log.read(path))
    assert [one.id for one in later.listing_of(folded).items] == ["D1"]


def test_the_index_lists_only_open_items_under_its_kind():
    folded = states.fold([added(), added(2, "D2"),
                          event(3, later.DUE, T1, id="D2", why=later.NEVER, reason="gone"),
                          added(4, "D3"),
                          event(5, later.ENDED, id="D3", how=later.REMOVED, reason="r")])
    rows = dict(index.ITEMS[index.LATER](folded))
    assert sorted(rows) == ["D1", "D2"]
    assert rows["D1"]["state"] == later.WAITING and "due_at" not in rows["D1"]
    assert (rows["D2"]["state"], rows["D2"]["why"], rows["D2"]["reason"]) == (
        later.DUE_STATE, later.NEVER, "gone")


@pytest.fixture
def project_rounds(tmp_path, add_project):
    add_project(PROJ, notes_root=tmp_path / "notes")
    return tmp_path / "notes" / "rounds"


def test_holding_names_the_projects_with_an_open_item(project_rounds):
    from moxi_rounds import write

    assert index.holding(index.LATER) in (None, [])
    write.record(write.Where(PROJ, project_rounds), by="scout", gates=[],
                 event=lambda view, result: write.Entry(
                     later.ADDED, {"id": "D1", "text": "t", "until": ["3d"],
                                   "machine": HERE}, log=write.PROJECT))
    assert index.holding(index.LATER) == [PROJ]
    write.record(write.Where(PROJ, project_rounds), by="scout", gates=[],
                 event=lambda view, result: write.Entry(
                     later.ENDED, {"id": "D1", "how": later.REMOVED, "reason": "r"},
                     log=write.PROJECT))
    assert index.holding(index.LATER) == []
