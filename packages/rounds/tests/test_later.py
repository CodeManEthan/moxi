"""The put-off list: its items and their events, the reader of a wait, the command, and
the look that brings an item back."""

from __future__ import annotations

import re
from dataclasses import replace

import pytest

from moxi_rounds import events, index, later, log, needs, opening, questions, reaching
from moxi_rounds import state as states
from moxi_rounds.errors import BadArgument, RoundsError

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


# -- the reader of a wait ----------------------------------------------------------------

#: 2026-05-01T09:00:00Z
NOW_S = 1_777_626_000


@pytest.fixture
def waited(project_rounds):
    """`proj-a/x` open with the stages B1 to B3; gives its log's path."""
    opening.open_round(f"{PROJ}/x", description="a placeholder round", by="planner",
                       flow="fix")
    path = log.round_log(project_rounds / "x")
    for stage in ("B1", "B2", "B3"):
        log.append(path, "stage.declared", {"id": stage, "repo": PROJ,
                                            "branch": f"b-{stage.lower()}"}, by="planner")
    return path


def test_a_wait_is_kept_in_full_and_a_date_as_a_utc_stamp():
    assert reaching.parse("proj-a/x:B3") == "proj-a/x:B3"
    assert reaching.parse("B3", round_name="proj-a/y") == "proj-a/y:B3"
    assert reaching.parse("installed:B3", round_name="proj-a/y") == "installed:proj-a/y:B3"
    assert reaching.parse("installed:proj-a/x:B3") == "installed:proj-a/x:B3"
    assert reaching.parse("round:proj-a/x") == "round:proj-a/x"
    assert reaching.parse("3d", now_s=NOW_S) == "2026-05-04T09:00:00Z"
    assert reaching.parse("12h", now_s=NOW_S) == "2026-05-01T21:00:00Z"
    assert reaching.parse("2026-05-04T09:00:00Z") == "2026-05-04T09:00:00Z"
    assert reaching.kind_of(reaching.parse("2027-01-15")) == reaching.DATE
    assert reaching.kind_of(reaching.parse("2027-01-15T09:00")) == reaching.DATE


@pytest.mark.parametrize("text", ["once the Mac test passes", "B3", "round:x", "0d",
                                  "2027-13-45", "next week"])
def test_a_wait_code_cant_read_is_refused_with_what_to_write(text):
    with pytest.raises(BadArgument) as raised:
        reaching.parse(text)
    said = f"{raised.value.reason} {raised.value.fix}"
    assert "round" in said or "date" in said or "day" in said


def test_a_date_comes_once_its_moment_has_passed():
    wait = reaching.parse("3d", now_s=NOW_S)
    assert reaching.read(wait, now_s=NOW_S).answer == reaching.WAITING
    assert reaching.read(wait, now_s=NOW_S + 3 * 86400).answer == reaching.COME
    assert reaching.read(wait, now_s=NOW_S + 3 * 86400).log is None


def test_a_stage_waits_then_comes_when_finished(waited):
    found = reaching.read("proj-a/x:B3")
    assert (found.answer, found.log, found.kept) == (reaching.WAITING, waited, True)
    log.append(waited, "finish.done", {"stage": "B3"}, by="lander")
    assert reaching.read("proj-a/x:B3").answer == reaching.COME


def test_a_stage_that_left_its_plan_or_was_never_there_can_never_come(waited):
    log.append(waited, "ruling.recorded", {"id": "C1", "record": "comms:4", "kind": "act",
                                           "rules": f"{questions.UNSTAGE}B3"}, by="lead")
    assert reaching.read("proj-a/x:B3").answer == reaching.NEVER
    assert reaching.read("proj-a/x:B7").answer == reaching.NEVER


def test_a_round_that_ended_without_the_stage_can_never_bring_it(waited):
    log.append(waited, "finish.done", {"stage": "B1"}, by="lander")
    log.append(waited, "round.closed", {}, by="lead")
    assert reaching.read("proj-a/x:B1").answer == reaching.COME
    found = reaching.read("proj-a/x:B3")
    assert found.answer == reaching.NEVER and "ended without B3" in found.reason


def test_a_round_wait_comes_when_it_closes_and_never_when_dropped(waited, project_rounds):
    assert reaching.read("round:proj-a/x").answer == reaching.WAITING
    log.append(waited, "round.closed", {}, by="lead")
    assert reaching.read("round:proj-a/x").answer == reaching.COME
    opening.open_round(f"{PROJ}/z", description="a placeholder round", by="planner",
                       flow="fix")
    log.append(log.round_log(project_rounds / "z"), "round.dropped", {"by": "lead"},
               by="lead")
    assert reaching.read("round:proj-a/z").answer == reaching.NEVER


def test_a_dropped_build_keeps_its_stage_waiting_and_names_its_line(waited):
    n = log.append(waited, "build.commissioned", {"stage": "B3", "repo": PROJ,
                                                  "branch": "b-b3"}, by="lead")["n"]
    log.append(waited, "build.dropped", {"stage": "B3", "by": "lead"}, by="lead")
    found = reaching.read("proj-a/x:B3")
    assert (found.answer, found.dropped) == (reaching.WAITING, (n,))


def test_a_round_not_found_or_unreadable_reads_unread(waited, project_rounds):
    found = reaching.read("proj-a/nowhere:B1")
    assert found.answer == reaching.UNREAD and "proj-a/nowhere" in found.reason
    assert reaching.read("proj-q/x:B1").answer == reaching.UNREAD
    with waited.open("ab") as fh:
        fh.write(b"not json\n")
    assert reaching.read("proj-a/x:B3").answer == reaching.UNREAD
    assert reaching.read("round:proj-a/x").answer == reaching.UNREAD


def test_a_need_reads_waiting_where_the_reader_says_unread(waited):
    with waited.open("ab") as fh:
        fh.write(b"not json\n")
    assert needs.read("proj-a/x:B3") == needs.WAITING
    with pytest.raises(RoundsError):
        needs.look("proj-a/x")


def test_installed_comes_at_finish_where_no_install_step_is_open(waited):
    log.append(waited, "finish.done", {"stage": "B3"}, by="lander")
    found = reaching.read("installed:proj-a/x:B3")
    assert found.answer == reaching.COME and not found.kept


def test_installed_waits_on_an_open_install_step_until_it_is_carried(waited, monkeypatch):
    from moxi_rounds import install_steps

    log.append(waited, "finish.done", {"stage": "B3"}, by="lander")
    log.append(waited, "switch.recorded", {
        "id": "N1", "what": "update the install", "how": "moxi update", "needs": "lead",
        "stage": "B3", "kind": "install", "landing": "abc123", "repo": PROJ,
        "prefix": "/opt/x", "host": "box-a"}, by="lander")
    carried = []
    monkeypatch.setattr(install_steps, "carry", lambda one, prefix=None: install_steps.Carry(
        carried=bool(carried), commit=None, why="the install is at an older commit"))
    found = reaching.read("installed:proj-a/x:B3")
    assert found.answer == reaching.WAITING and "older commit" in found.reason
    assert not found.kept
    carried.append(True)
    assert reaching.read("installed:proj-a/x:B3").answer == reaching.COME


def test_inside_a_reading_block_an_unchanged_log_is_read_once(waited, monkeypatch):
    real = log.read_round
    reads = []
    monkeypatch.setattr(log, "read_round", lambda path: reads.append(path) or real(path))
    with needs.reading():
        reaching.read("proj-a/x:B3")
        reaching.read("proj-a/x:B2")
        reaching.read("round:proj-a/x")
    assert reads == [waited]


# -- the writes --------------------------------------------------------------------------

@pytest.fixture
def lists(waited, monkeypatch):
    """`proj-a/x` as `waited` makes it, with the stages B1 to B3, comms' queue owner read
    as nobody; gives the round's log."""
    monkeypatch.setattr(later, "_queue_owner", lambda: None)
    return waited


def put(text="tidy the cache reader", until=("proj-a/x:B3",), target=f"{PROJ}/x", **more):
    return later.add(target, text, until=list(until), by="scout", machine=HERE, **more)


def test_add_puts_the_item_on_its_projects_list_with_its_round(lists):
    done = put(owner="kestrel", record="comms:9")
    assert (done.project, done.item.id, done.item.round) == (PROJ, "D1", f"{PROJ}/x")
    assert done.event["type"] == later.ADDED
    _, listing = later.read(PROJ)
    assert listing.find("D1").until == ("proj-a/x:B3",)
    assert put("another", until=("B2",)).item.until == ("proj-a/x:B2",)
    assert later.read(PROJ)[1].next_id() == "D3"


def test_add_with_a_project_has_no_round(lists):
    assert put(target=PROJ, until=("round:proj-a/x",)).item.round is None


def test_a_stage_in_place_of_words_is_an_item_that_starts_it(lists):
    alone = put("B2", until=())
    assert (alone.item.stage, alone.item.text, alone.item.until) == (
        "proj-a/x:B2", "start proj-a/x:B2", ())
    assert alone.event["stage"] == "proj-a/x:B2"
    events.check(later.ADDED, {"id": "D1", "text": "start proj-a/x:B2", "until": [],
                               "machine": HERE, "stage": "proj-a/x:B2"})
    full = later.add(PROJ, "proj-a/x:B3", until=["2d"], by="scout", machine=HERE)
    assert (full.item.stage, full.item.round) == ("proj-a/x:B3", None)
    assert later.data(full.item, PROJ, NOW_S)["stage"] == "proj-a/x:B3"
    assert later.body(full.item)["stage"] == "proj-a/x:B3"


def test_a_stage_to_start_is_refused_when_not_planned_named_twice_or_of_no_round(
        lists, add_project):
    from moxi_rounds.errors import Refused

    for text in ("B7", "proj-a/x:B9"):
        with pytest.raises(Refused) as raised:
            put(text, until=())
        [unmet] = raised.value.unmet
        assert "its stages are B1, B2, B3" in unmet.reason
        assert unmet.fix == "moxi rounds show proj-a/x"
    log.append(lists, "build.commissioned", {"stage": "B1", "build": "b1"}, by="planner")
    with pytest.raises(Refused) as raised:
        put("B1", until=())
    assert "has a build" in raised.value.unmet[0].reason
    put("B2", until=())
    with pytest.raises(Refused) as raised:
        put("proj-a/x:B2", until=(), target=PROJ)
    assert "D1 of proj-a starts proj-a/x:B2 already" in raised.value.unmet[0].reason
    assert "later wait proj-a D1" in raised.value.unmet[0].fix
    with pytest.raises(BadArgument) as raised:
        put("B2", until=(), target=PROJ)
    assert "no round" in raised.value.reason


@pytest.mark.parametrize(("target", "text", "first_target", "first_text"), [
    ("proj-b", "proj-a/x:B2", "proj-a/x", "B2"),
    ("proj-a/x", "B2", "proj-b", "proj-a/x:B2"),
    ("proj-a", "x:B2", "proj-b", "proj-a/x:B2"),
])
def test_a_second_item_for_a_stage_is_refused_across_project_lists(
        lists, add_project, tmp_path, target, text, first_target, first_text):
    from moxi_rounds.errors import Refused

    add_project("proj-b", notes_root=tmp_path / "other-notes")
    first = put(first_text, until=("2d",), target=first_target)

    with pytest.raises(Refused) as raised:
        put(text, until=("3d",), target=target)

    [unmet] = raised.value.unmet
    assert unmet.reason.startswith(f"D1 of {first.project} starts proj-a/x:B2 already: ")
    assert f"moxi rounds later wait {first.project} D1 --until WAIT" in unmet.fix
    assert [(project, one.id) for project, one in later.gather(None)[0]] == [
        (first.project, "D1")]


def test_an_unreadable_other_projects_log_does_not_refuse_a_new_stage_item(
        lists, add_project, tmp_path):
    notes_dir = tmp_path / "other-notes"
    add_project("proj-b", notes_root=notes_dir)
    path = log.project_log(notes_dir / "rounds")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("not JSON\n", encoding="utf-8")

    assert put("B2", until=()).item.stage == "proj-a/x:B2"


def test_here_moves_an_item_that_starts_a_stage_and_keeps_its_waits(lists):
    put("B2", until=("2d",))
    put()
    moved = later.wait(PROJ, "D1", until=[], here=True, by="scout", machine=THERE)
    assert moved.item.machine == THERE and len(moved.item.until) == 1
    assert moved.item.until == later.read(PROJ)[1].find("D1").until
    with pytest.raises(BadArgument) as raised:
        later.wait(PROJ, "D2", until=[], here=True, by="scout")
    assert "names none" in raised.value.reason and "--until" in raised.value.fix


def test_add_needs_a_wait_code_can_read(lists):
    with pytest.raises(BadArgument) as raised:
        put(until=())
    assert "--until" in raised.value.fix
    with pytest.raises(BadArgument):
        put(until=("once the Mac test passes",))


def test_a_wait_that_came_or_can_never_come_is_refused(lists):
    from moxi_rounds.errors import Refused

    log.append(lists, "finish.done", {"stage": "B1"}, by="lander")
    with pytest.raises(Refused) as raised:
        put(until=("proj-a/x:B1",))
    assert "has come" in str(raised.value) and "do it now" in str(raised.value)
    with pytest.raises(Refused) as raised:
        put(until=("proj-a/x:B9",))
    assert "B9 is not a stage of proj-a/x" in str(raised.value)
    assert "moxi rounds show proj-a/x" in str(raised.value)
    with pytest.raises(RoundsError):
        put(until=("proj-a/nope:B1",))
    assert later.read(PROJ)[1].items == ()


def test_the_same_words_from_the_same_round_are_refused_naming_the_first(lists):
    from moxi_rounds.errors import Refused

    put()
    with pytest.raises(Refused) as raised:
        put(until=("B2",))
    assert "D1" in str(raised.value) and "later wait proj-a D1" in str(raised.value)
    assert put(target=PROJ).item.id == "D2"


def test_wait_sets_a_new_wait_and_moves_the_item_to_that_machine(lists):
    put()
    done = later.wait(PROJ, "D1", until=["B2"], by="scout", machine=THERE)
    assert done.item.until == ("proj-a/x:B2",)
    assert done.item.machine == THERE and done.item.state == later.WAITING


def test_done_takes_a_pointer_a_commit_or_a_stage_in_a_plan(lists):
    from moxi_rounds.errors import Refused

    put()
    put("two", until=("B2",))
    with pytest.raises(Refused) as raised:
        later.done(PROJ, "D1", record="it went fine", by="scout")
    assert "shows nothing" in str(raised.value)
    with pytest.raises(Refused):
        later.done(PROJ, "D1", record="proj-a/x:B9", by="scout")
    assert later.done(PROJ, "D1", record="proj-a/x:B2", by="scout").item.ended.how == \
        later.DONE
    assert later.done(PROJ, "D2", record="0123abcd", by="scout").item.ended.record == \
        "0123abcd"


def test_anything_on_an_ended_item_says_how_and_when_it_ended(lists):
    from moxi_rounds.errors import Refused

    put()
    later.remove(PROJ, "D1", reason="the cache went away", by="scout")
    for act in (lambda: later.wait(PROJ, "D1", until=["B2"], by="scout"),
                lambda: later.done(PROJ, "D1", record="comms:3", by="scout"),
                lambda: later.remove(PROJ, "D1", reason="again", by="scout")):
        with pytest.raises(Refused) as raised:
            act()
        assert "D1 of proj-a ended: removed by scout" in str(raised.value)
    with pytest.raises(Refused) as raised:
        later.done(PROJ, "D7", record="comms:3", by="scout")
    assert "holds no item D7" in str(raised.value)


def test_an_item_the_user_asked_for_is_removed_only_with_a_pointer(lists):
    from moxi_rounds.errors import Refused

    put(record="comms:9")
    with pytest.raises(Refused) as raised:
        later.remove(PROJ, "D1", reason="not wanted", by="scout")
    assert "comms:9" in str(raised.value) and "--record PTR" in str(raised.value)
    done = later.remove(PROJ, "D1", reason="not wanted", record="comms:12", by="scout")
    assert (done.item.ended.how, done.item.ended.record) == (later.REMOVED, "comms:12")


# -- who hears of it ---------------------------------------------------------------------

def test_the_names_go_owner_round_lead_project_lead_queue_owner(lists, monkeypatch):
    from moxi_rounds import folders, leads

    item = put(owner="kestrel").item
    assert later.names(item, PROJ, queue_owner=lambda: "keeper") == [
        ("kestrel", later.OWNER), ("keeper", later.QUEUE_OWNER)]
    leads.mark(f"{PROJ}/x", "lead-x", by="planner")
    real = folders.home
    monkeypatch.setattr(folders, "home", lambda project, settings=None: __import__(
        "dataclasses").replace(real(project, settings), lead="lead-p"))
    assert later.names(item, PROJ, queue_owner=lambda: "lead-p") == [
        ("kestrel", later.OWNER), ("lead-x", later.ROUND_LEAD),
        ("lead-p", later.PROJECT_LEAD)]
    assert later.hears(item, PROJ, queue_owner=lambda: None) == "kestrel (its owner)"


def test_with_no_name_at_all_it_says_where_it_reads_due(lists):
    item = put(target=PROJ, until=("round:proj-a/x",)).item
    said = later.hears(item, PROJ, queue_owner=lambda: None)
    assert said.startswith("nobody yet") and "moxi rounds later list proj-a" in said


# -- the command and what is seen --------------------------------------------------------

def run(capsys, *argv):
    from moxi_rounds import cli

    code = cli.main(list(argv))
    found = capsys.readouterr()
    return code, found.out, found.err


def test_both_helps_say_a_small_fault_goes_on_the_small_fix_list(capsys):
    for argv in (["later", "--help"], ["later", "add", "--help"]):
        code, out, _ = run(capsys, *argv)
        flat = " ".join(out.split())
        assert code == 0
        assert "A small fault never goes here, also when it has to wait for a build" in flat
        assert "moxi rounds fix add PROJECT NAME" in flat and "--after ROUND:B<n>" in flat
        assert "If it keeps no such list, mend the fault now." in flat


def test_the_skill_says_to_write_the_item_and_which_list_takes_a_small_fault():
    from importlib import resources

    text = (resources.files("moxi_rounds") / "skills" / "moxi-rounds" / "SKILL.md"
            ).read_text(encoding="utf-8")
    section = " ".join(text.split("## Putting work off", 1)[1].split("\n## ")[0].split())
    assert "write the item" in section and "quote its id" in section
    assert "A small fault never goes on the put-off list, also when it has to wait" in section
    assert "small-fix list (`moxi rounds fix add`, with `--after` for the build)" in section
    assert "or where the project keeps its small faults" in section
    assert {*re.findall(r"--[a-z][a-z-]*", section)} == {"--after"}
    assert "If it keeps no such list, mend the fault now." in section


def test_add_prints_the_id_what_it_waits_for_and_who_hears(lists, capsys):
    code, out, _ = run(capsys, "later", "add", f"{PROJ}/x", "tidy it", "--until", "B3",
                       "--owner", "kestrel", "--as", "scout")
    assert code == 0
    assert out.splitlines()[:2] == ["added: proj-a D1, waiting for proj-a/x:B3",
                                    "  hears of it when due: kestrel (its owner)"]


def test_add_says_where_the_notice_goes_if_the_round_closes(lists, looked, capsys):
    code, out, _ = run(capsys, "later", "add", f"{PROJ}/x", "tidy it", "--until", "3d",
                       "--as", "scout")
    assert code == 0
    assert "lead-x (its round's lead) while the round is open" in out
    assert "otherwise the project's lead or comms' queue owner" in out


@pytest.mark.parametrize(("wait", "reason", "fix"), [
    ("proj-a/x:N9", "has no switch N9; its switches are N1", "show proj-a/x"),
    ("proj-a/x:Q9", "has no question Q9; its questions are Q1", "show proj-a/x"),
    ("proj-a:P9", "has no question P9", "list proj-a --questions"),
])
def test_unknown_records_name_what_exists_and_where_to_look(lists, capsys, wait, reason, fix):
    from moxi_rounds import switches

    switches.record(f"{PROJ}/x", what="the cache", how="turn on the cache",
                    needs="lead", by="planner")
    assert run(capsys, "ask", f"{PROJ}/x", "Use the cache?", "--from", "comms:11",
               "--as", "scout")[0] == 0
    code, _, err = run(capsys, "later", "add", f"{PROJ}/x", "tidy it", "--until", wait)
    assert code == 3
    assert reason in err and f"moxi rounds {fix}" in err


def test_add_says_when_installed_means_no_more_than_finished(lists, capsys):
    code, out, _ = run(capsys, "later", "add", PROJ, "tidy it", "--until",
                       "installed:proj-a/x:B3", "--as", "scout")
    assert code == 0
    assert "installed: here means no more than finished" in out


def test_the_refusals_exit_as_the_rest_of_rounds_does(lists, capsys):
    assert run(capsys, "later", "add", PROJ, "tidy it", "--as", "s")[0] == 2
    assert run(capsys, "later", "add", PROJ, "B7", "--until", "3d", "--as", "s")[0] == 2
    assert run(capsys, "later", "add", PROJ, "x", "--until", "proj-a/x:B9",
               "--as", "s")[0] == 3
    assert run(capsys, "later", "done", PROJ, "D1", "--as", "s")[0] == 2
    assert run(capsys, "later", "remove", PROJ, "D1", "--as", "s")[0] == 2


@pytest.mark.parametrize("wait", ["2027-02-30T00:00:00Z", "1000000000000d"])
def test_later_add_refuses_invalid_calendar_waits_as_usage_errors(lists, capsys, wait):
    code, _, err = run(capsys, "later", "add", PROJ, "tidy it", "--until", wait,
                       "--as", "scout")
    assert code == 2
    assert "--until" in err and reaching.CANT_READ in err


def test_list_shows_the_due_first_then_the_waiting_and_json_keeps_them(lists, capsys):
    put()
    put("two", until=("B2",))
    from moxi_rounds import write

    write.record(write.Where(PROJ, lists.parent.parent), by="look", gates=[],
                 event=lambda view, result: write.Entry(
                     later.DUE, {"id": "D2", "why": later.COME, "reason": "B2 finished"},
                     log=write.PROJECT))
    code, out, _ = run(capsys, "later", "list", PROJ)
    lines = out.splitlines()
    assert code == 0
    assert lines[0].startswith("D2   due") and "B2 finished" in lines[0]
    assert lines[1].startswith("D1   waiting") and "proj-a/x:B3" in lines[1]
    code, out, _ = run(capsys, "later", "list", PROJ, "--due")
    assert len(out.splitlines()) == 1
    import json

    code, out, _ = run(capsys, "later", "list", "--json")
    found = json.loads(out)
    assert [(one["project"], one["id"], one["state"]) for one in found["items"]] == [
        (PROJ, "D2", later.DUE_STATE), (PROJ, "D1", later.WAITING)]
    later.remove(PROJ, "D1", reason="r", by="scout")
    code, out, _ = run(capsys, "later", "list", f"{PROJ}/x", "--ended")
    assert [line.split()[0] for line in out.splitlines()] == ["D2", "D1"]


def test_all_projects_list_reads_waits_missing_from_the_local_index(
        lists, looked, capsys, monkeypatch):
    import json

    project_log = log.project_log(lists.parent.parent)
    log.append(project_log, later.ADDED, {
        "id": "D1", "text": "shared item", "until": [f"{PROJ}/x:B3"], "machine": THERE,
    }, by="scout")
    assert index.holding(later.KIND) == []

    def ids(*args):
        code, out, _ = run(capsys, "later", "list", "--json", *args)
        assert code == 0
        return [(one["project"], one["id"]) for one in json.loads(out)["items"]]

    before = ids()
    looked(Comms())
    after = ids()
    monkeypatch.setattr(index, "DERIVED", index.DERIVED + 1)
    assert before == after == ids() == ids(PROJ) == [(PROJ, "D1")]


def test_next_ends_with_a_line_for_each_due_item(lists, capsys):
    from moxi_rounds import next_step, write

    put()
    put("of the project", target=PROJ, until=("round:proj-a/x",))
    put("waits still", until=("B2",))
    for item_id in ("D1", "D2"):
        write.record(write.Where(PROJ, lists.parent.parent), by="look", gates=[],
                     event=lambda view, result, item_id=item_id: write.Entry(
                         later.DUE, {"id": item_id, "why": later.NEVER,
                                     "reason": "it can never come"}, log=write.PROJECT))
    said = next_step.read(f"{PROJ}/x")
    assert [one["id"] for one in said["later"]] == ["D1", "D2"]
    assert said["later_waiting"] == 1
    text = next_step.as_text(said)
    assert "later: 1 waiting" in text
    assert "later: proj-a D1 due 0 min: it can never come; tidy the cache reader" in text
    assert "later: proj-a D2 due" in text and "D3" not in text


def test_show_lists_only_the_rounds_due_and_waiting_items(lists, capsys):
    import json

    put("still waiting", until=("B2",))
    put("now due")
    put("of the project", target=PROJ, until=("round:proj-a/x",))
    put("ended", until=("B1",))
    later.done(PROJ, "D4", record="comms:12", by="scout")
    path = log.project_log(lists.parent.parent)
    log.append(path, later.DUE, {"id": "D2", "why": later.COME, "reason": "B3 finished"},
               by="look")

    code, out, _ = run(capsys, "show", f"{PROJ}/x")
    assert code == 0
    assert out.index("D2   due") < out.index("D1   waiting")
    assert "of the project" not in out and "D4" not in out
    code, out, _ = run(capsys, "show", f"{PROJ}/x", "--json")
    assert code == 0
    assert [(one["id"], one["state"]) for one in json.loads(out)["later"]] == [
        ("D2", later.DUE_STATE), ("D1", later.WAITING)]


# -- the look ----------------------------------------------------------------------------

class Send:
    def __init__(self, state, code=None, deliveries=None):
        self.state, self.code, self.deliveries = state, code, deliveries or {}


class Told:
    def __init__(self, key, state, sends=(), why="", *, already_told=False):
        self.key, self.state, self.sends = key, state, tuple(sends)
        self.why, self.already_told = why, already_told


class Comms:
    """comms' teller as the look uses it: each tell answers by `answer(key, to)`, and a
    key told once is kept, as comms keeps it."""

    def __init__(self, answer=None, names=None):
        self.calls, self.kept = [], {}
        self.answer = answer or (lambda key, to: Told(key, "sent", [Send("sent")]))
        self.names = names or {}

    def tell(self, module, name, key, to, text, **options):
        if key in self.kept:
            return Told(key, self.kept[key].state, self.kept[key].sends, already_told=True)
        self.calls.append({"key": key, "to": list(to), "text": text, **options})
        self.kept[key] = self.answer(key, to)
        return self.kept[key]

    def retry_told(self, module, prefix=None):
        return ()

    def identity_state(self, name):
        found = self.names.get(name)
        if isinstance(found, Exception):
            raise found
        return __import__("types").SimpleNamespace(state=found or "held")


@pytest.fixture
def looked(lists):
    """`lists` with `proj-a/x` led by lead-x; gives a function that looks as this
    machine, or another, at a moment, and the lines it said."""
    import time

    from moxi_rounds import later_look, leads

    leads.mark(f"{PROJ}/x", "lead-x", by="planner")
    said = []
    now_s = time.time()
    look = later_look.look

    def run(comms, *, after_s=0.0, machine=HERE, settings=None):
        look(comms=comms, now_s=now_s + after_s, machine=machine, say=said.append,
             settings=settings)
        return said

    return run


def finish(path, stage="B3"):
    log.append(path, "finish.done", {"stage": stage}, by="lander")


def item_of(item_id="D1"):
    return later.read(PROJ)[1].find(item_id)


def test_marking_a_switch_notices_its_item_and_a_close_keeps_both(
        lists, looked, capsys, monkeypatch):
    from moxi_rounds import later_look, switches

    name = f"{PROJ}/x"
    switches.record(name, what="the cache", how="turn on the cache", needs="lead",
                    stage="B3", by="planner")
    put(until=(f"{name}:N1",))
    put("another task", until=("3d",))
    comms = Comms()
    looked(comms)
    assert not comms.calls
    for stage in ("B1", "B2", "B3"):
        finish(lists, stage)
    monkeypatch.setattr(later_look, "look",
                        lambda **options: looked(comms))
    monkeypatch.setattr(later, "_queue_owner", lambda: "keeper")
    code, out, _ = run(capsys, "mark", name, "N1", "--done", "--record", "comms:12",
                       "--as", "planner")
    assert code == 0
    assert f"closed {name}:" in out
    assert "put-off work stays open: D1, D2" in out
    [call] = comms.calls
    assert call["to"] == ["keeper"]
    assert "N1 was turned on" in call["text"]
    assert item_of().state == later.DUE_STATE
    assert item_of("D2").state == later.WAITING


@pytest.mark.parametrize(("kind", "fields", "reason"), [
    ("ruling.recorded", {"id": "C1", "rules": "N1=off", "kind": "act",
                         "record": "comms:21"}, "was ruled off"),
    ("ruling.recorded", {"id": "C1", "rules": "unstage:B3", "kind": "act",
                         "record": "comms:21"}, "stage B3 left its plan"),
    ("verdict.recorded", {"stage": "B3", "switches": [
        {"id": "N1", "key": "rounds:notices.timer", "needs": "none"}]}, "is not a switch"),
])
def test_a_switch_wait_ends_with_its_own_reason(lists, looked, kind, fields, reason):
    name = f"{PROJ}/x"
    log.append(lists, "switch.recorded", {"id": "N1", "key": "rounds:notices.timer",
                                          "stage": "B3", "needs": "lead",
                                          "how": "turn on the timer"}, by="planner")
    put(until=(f"{name}:N1", "3d"))
    comms = Comms()
    looked(comms)
    assert not comms.calls
    log.append(lists, kind, fields, by="planner")
    looked(comms)
    assert item_of().why == later.NEVER
    assert reason in item_of().reason and reason in comms.calls[0]["text"]


@pytest.mark.parametrize(("target", "record"), [(PROJ, "P1"), (f"{PROJ}/x", "Q1")])
def test_withdrawing_a_question_ends_its_wait(lists, looked, capsys, target, record):
    assert run(capsys, "ask", target, "Use the cache?", "--from", "comms:11",
               "--as", "scout")[0] == 0
    put(until=(f"{target}:{record}",))
    comms = Comms()
    looked(comms)
    assert not comms.calls
    assert run(capsys, "rule", target, f"withdraw:{record}", "--record", "comms:12",
               "--as", "planner")[0] == 0
    looked(comms)
    assert item_of().why == later.NEVER
    assert f"{target}:{record} was withdrawn" in comms.calls[0]["text"]


def test_moved_question_wakes_on_a_change_to_the_destination_log(lists, looked, capsys):
    name = f"{PROJ}/x"
    assert run(capsys, "ask", name, "Use the cache?", "--from", "comms:11",
               "--as", "scout")[0] == 0
    put(until=(f"{name}:Q1",))
    comms = Comms()
    looked(comms)
    assert run(capsys, "ask", PROJ, "--move", f"{name}:Q1", "--record", "comms:12",
               "--as", "planner")[0] == 0
    looked(comms)
    assert run(capsys, "ask", name, "--adopt", "P1", "--as", "planner")[0] == 0
    looked(comms)
    assert run(capsys, "ask", PROJ, "--move", f"{name}:Q2", "--record", "comms:13",
               "--as", "planner")[0] == 0
    looked(comms)
    assert not comms.calls
    assert run(capsys, "rule", PROJ, "P2", "--record", "comms:14",
               "--text", "Use it.", "--said", "Use it.", "--as", "planner")[0] == 0
    looked(comms)
    assert item_of().why == later.COME
    assert f"{PROJ}:P2 was ruled" in comms.calls[0]["text"]


def test_the_look_rereads_an_old_project_row_without_later_items(lists, looked):
    put()
    comms = Comms()
    looked(comms)
    with index._writing(None) as conn:
        conn.execute("DELETE FROM items WHERE project = ? AND kind = ?", (PROJ, index.LATER))
        conn.execute("UPDATE logs SET derived = 44 WHERE project = ?", (PROJ,))
    assert index.holding(index.LATER) == []
    finish(lists)
    looked(comms)
    assert index.holding(index.LATER) == [PROJ]
    assert item_of().state == later.DUE_STATE
    assert len(comms.calls) == 1


def test_a_landed_build_brings_one_message_to_the_rounds_lead_and_no_second(lists, looked):
    comms = Comms()
    put()
    looked(comms)
    assert comms.calls == [] and item_of().state == later.WAITING
    finish(lists)
    for _tick in range(4):
        looked(comms)
    assert [call["to"] for call in comms.calls] == [["lead-x"]]
    call = comms.calls[0]
    assert call["expires"] == "never" and call["retry_reserved"] is True
    assert call["heads_up"] and "D1 (tidy the cache reader)" in call["text"]
    item = item_of()
    assert item.state == later.DUE_STATE and item.why == later.COME
    assert item.was_told(later.TOLD_DUE)


def test_a_date_that_passed_while_no_look_ran_is_told_at_the_first_look_after(
        lists, looked):
    comms = Comms()
    put(until=("2d",))
    looked(comms, after_s=86400)
    assert comms.calls == []
    looked(comms, after_s=30 * 86400)
    assert len(comms.calls) == 1 and item_of().why == later.COME


def test_mail_to_a_cold_owner_is_still_there_after_a_day(lists, looked):
    comms = Comms(lambda key, to: Told(key, "sent", [Send("sent", deliveries={
        "kestrel": "held-cold"})]))
    put(owner="kestrel")
    finish(lists)
    looked(comms)
    looked(comms, after_s=25 * 3600)
    looked(comms, after_s=6 * 86400)
    assert [call["to"] for call in comms.calls] == [["kestrel"]]
    assert comms.calls[0]["expires"] == "never" and comms.calls[0]["heads_up"]
    assert item_of().passed == ()


def _interval(days):
    from moxi import config
    from moxi_rounds import settings

    return settings.check(config.check_text(settings.MODULE, settings.schema(),
                                            f"[projects.{PROJ}]\nlater_again_days = {days}\n"))


def _project_lead(name):
    from moxi import cli

    assert cli.main(["projects", "set", PROJ, "--lead", name]) == 0


def test_due_work_leaves_the_waiting_list_after_comms_is_installed_and_tells_its_owner(
        lists, looked, monkeypatch):
    from moxi_rounds import listing, telling as tells

    def listed():
        waiting = listing.waiting(PROJ, read_git=False)
        return [one.id for one in dict(waiting.found)["later"]]

    put(owner="owner-a")
    finish(lists)
    monkeypatch.setattr(tells, "comms_at", lambda: (None, 0))
    looked(tells.LOAD)
    assert listed() == ["D1"]

    comms = Comms()
    monkeypatch.setattr(tells, "comms_at", lambda: (comms, tells.HEADS_UP_INTERFACE))
    looked(tells.LOAD)
    assert [call["to"] for call in comms.calls] == [["owner-a"]]
    assert item_of().was_told(later.TOLD_DUE)
    assert listed() == []


@pytest.mark.parametrize("lead,reminded", [("lead-p", ["lead-p", "owner-a"]),
                                           ("owner-a", ["owner-a"]), (None, ["owner-a"])])
def test_a_due_item_is_reminded_then_waits_on_the_operator(lists, looked, lead, reminded):
    from moxi import times
    from moxi_rounds import listing

    settings = _interval(1)
    if lead is not None:
        _project_lead(lead)
    comms = Comms()
    put(owner="owner-a")
    finish(lists)
    looked(comms, settings=settings)
    first = times.read_local(item_of().delivered(reminder=False).ended_at)

    def listed(after_s):
        rows = listing.waiting(PROJ, settings=settings, now=log.stamp(first + after_s),
                               read_git=False)
        return [one.id for one in dict(rows.found)["later"]]

    looked(comms, settings=settings, after_s=later.DAY_S - 1)
    assert [one["to"] for one in comms.calls] == [["owner-a"]]
    assert listed(later.DAY_S - 1) == []
    looked(comms, settings=settings, after_s=later.DAY_S)
    assert sorted(one["to"][0] for one in comms.calls[1:]) == reminded
    assert all(one["heads_up"] and one["expires"] == "never" for one in comms.calls)
    assert listed(2 * later.DAY_S - 1) == []
    assert listed(2 * later.DAY_S) == ["D1"]
    looked(comms, settings=settings, after_s=3 * later.DAY_S)
    assert len(comms.calls) == 1 + len(reminded)


def test_a_reminder_survives_a_cut_between_delivery_and_recording(lists, looked, monkeypatch):
    from moxi_rounds import later_look

    settings = _interval(1)
    put(owner="owner-a")
    finish(lists)
    comms = Comms()
    looked(comms, settings=settings)
    _project_lead("lead-p")
    ended = later_look._ended

    def cut(api, told, to):
        if to == "owner-a":
            raise OSError("cut off after delivery")
        return ended(api, told, to)

    with monkeypatch.context() as patch:
        patch.setattr(later_look, "_ended", cut)
        looked(comms, settings=settings, after_s=later.DAY_S)
    open_key = item_of().open_telling().key
    assert open_key == "/".join(comms.calls[1]["key"])
    looked(comms, settings=settings, after_s=later.DAY_S + 1)
    looked(comms, settings=settings, after_s=2 * later.DAY_S)
    assert [one["to"] for one in comms.calls] == [["owner-a"], ["owner-a"], ["lead-p"]]
    assert item_of().open_telling() is None
    assert item_of().was_told(later.REMIND_OWNER) and item_of().was_told(later.REMIND_LEAD)


def test_zero_sends_only_once_and_lists_the_item_after_the_default_interval(lists, looked):
    from moxi import times
    from moxi_rounds import listing

    settings = _interval(0)
    put(owner="owner-a")
    finish(lists)
    comms = Comms()
    looked(comms, settings=settings)
    first = times.read_local(item_of().delivered(reminder=False).ended_at)
    for after_s, expected in ((6 * later.DAY_S, []), (7 * later.DAY_S, ["D1"])):
        looked(comms, settings=settings, after_s=after_s)
        found = listing.waiting(PROJ, settings=settings, now=log.stamp(first + after_s),
                                read_git=False)
        assert [one.id for one in dict(found.found)["later"]] == expected
    assert len(comms.calls) == 1


def test_work_left_at_landing_gets_the_same_reminder(lists, looked):
    from moxi_rounds import write

    home, _ = later.read(PROJ)
    _project_lead("lead-p")
    write.record(write.Where(PROJ, home.rounds_dir), by="lander",
                 event=lambda view, _: later.landed_entries(
                     later.fold(view.project_events), f"{PROJ}/x", "B3",
                     owed="check the screen", left=(), machine=HERE))
    settings = _interval(1)
    comms = Comms()
    looked(comms, settings=settings)
    assert [one["to"] for one in comms.calls] == [["lead-x"]]
    looked(comms, settings=settings, after_s=later.DAY_S)
    assert sorted(one["to"][0] for one in comms.calls[1:]) == ["lead-p", "lead-x"]
    assert all("check the screen" in one["text"] and "small-fix list" in one["text"]
               for one in comms.calls)


def test_a_planned_build_gets_a_reminder_if_its_items_wait_can_never_come(
        lists, looked, monkeypatch):
    from moxi_rounds import starting

    put("B2", until=("2d",), owner="owner-a")
    home, _ = later.read(PROJ)
    log.append(log.project_log(home.rounds_dir), later.DUE,
               {"id": "D1", "why": later.NEVER, "reason": "the item’s wait will never come"},
               by="look")
    monkeypatch.setattr(starting, "planned", lambda name, stage, **_: starting.Planned(
        name, stage, starting.ALL_PLANNED, "the build is all planned"))
    settings = _interval(1)
    comms = Comms()
    looked(comms, settings=settings)
    looked(comms, settings=settings, after_s=later.DAY_S)
    assert [one["to"] for one in comms.calls] == [["owner-a"], ["owner-a"]]
    assert "the item’s wait will never come" in comms.calls[1]["text"]


@pytest.mark.parametrize("how", (later.DONE, later.REMOVED, later.STARTED, later.WAITS))
def test_a_changed_item_does_not_get_its_old_reminder(lists, looked, how):
    settings = _interval(1)
    put(owner="owner-a")
    finish(lists)
    comms = Comms()
    looked(comms, settings=settings)
    home, _ = later.read(PROJ)
    path = log.project_log(home.rounds_dir)
    if how == later.WAITS:
        later.wait(PROJ, "D1", until=["5d"], by="scout", machine=HERE)
    else:
        log.append(path, later.ENDED, {"id": "D1", "how": how}, by="scout")
    looked(comms, settings=settings, after_s=2 * later.DAY_S)
    assert len(comms.calls) == 1
    if how == later.WAITS:
        looked(comms, settings=settings, after_s=6 * later.DAY_S)
        assert len(comms.calls) == 2 and not item_of().was_told(later.REMIND_OWNER)
        looked(comms, settings=settings, after_s=7 * later.DAY_S)
        assert len(comms.calls) == 3 and item_of().was_told(later.REMIND_OWNER)


def test_an_owner_name_nobody_ever_held_passes_to_the_rounds_lead(lists, looked):
    comms = Comms(lambda key, to: Told(key, "sent", [Send("sent")]) if to != ["ghost"]
                  else Told(key, "incomplete", [Send("refused", code="never-bound")]))
    put(owner="ghost")
    finish(lists)
    looked(comms)
    assert [call["to"] for call in comms.calls] == [["ghost"], ["lead-x"]]
    assert "These were ghost's, who can't get mail." in comms.calls[1]["text"]
    assert item_of().passed == ("ghost",)


def test_fallback_shares_the_same_recipients_batch_limit(lists, looked):
    def answer(key, to):
        if to == ["ghost"]:
            return Told(key, "incomplete", [Send("refused", code="never-bound")])
        return Told(key, "sent", [Send("sent")])

    comms = Comms(answer)
    put()
    put("waiting for someone who can get mail", owner="ghost")
    finish(lists)
    looked(comms)
    assert [call["to"] for call in comms.calls].count(["lead-x"]) == 1
    assert item_of("D2").passed == ("ghost",)
    looked(comms)
    looked(comms)
    assert [call["to"] for call in comms.calls].count(["lead-x"]) <= 2
    for item_id in ("D1", "D2"):
        assert sum(call["to"] == ["lead-x"] and f"- {item_id} (" in call["text"]
                   for call in comms.calls) == 1
        assert item_of(item_id).was_told(later.TOLD_DUE)


def test_a_refused_session_name_passes_and_a_slow_daemon_keeps_the_item(lists, looked):
    refused = lambda key, to: (Told(key, "incomplete", [Send("refused", code=reaching_code)])
                               if to[0] in ("agent-7", "slow-one")
                               else Told(key, "sent", [Send("sent")]))
    reaching_code = "resolve-refused"
    comms = Comms(refused, names={"agent-7": ValueError("a session's own name"),
                                  "slow-one": "offline"})
    put(owner="agent-7")
    put("another", owner="slow-one")
    finish(lists)
    looked(comms)
    assert item_of("D1").passed == ("agent-7",)
    assert item_of("D2").passed == () and not item_of("D2").was_told(later.TOLD_DUE)
    assert ["lead-x"] in [call["to"] for call in comms.calls]
    looked(comms, after_s=600)
    assert sum(call["to"] == ["slow-one"] for call in comms.calls) == 1
    looked(comms, after_s=2 * 3600)
    assert sum(call["to"] == ["slow-one"] for call in comms.calls) == 2


def test_once_taken_the_writers_machine_sends_nothing_more_an_owed_send_included(
        lists, looked):
    from moxi_rounds import write

    trying = Comms(lambda key, to: Told(key, "trying"))
    put()
    finish(lists)
    looked(trying)
    assert item_of().open_telling() is not None
    write.record(write.Where(PROJ, lists.parent.parent), by="look", gates=[],
                 event=lambda view, result: write.Entry(
                     later.TAKEN, {"id": "D1", "machine": THERE}, log=write.PROJECT))
    comms = Comms()
    looked(comms, after_s=7200)
    assert comms.calls == []
    assert item_of().tellings[0].outcome == later.CLOSED
    looked(comms, after_s=7200, machine=THERE)
    assert [call["to"] for call in comms.calls] == [["lead-x"]]


def test_another_machine_takes_an_item_over_after_a_day_by_the_logs_alone(lists, looked):
    comms = Comms()
    put()
    finish(lists)
    looked(comms, machine=THERE)
    assert item_of().state == later.WAITING and comms.calls == []
    looked(comms, after_s=25 * 3600, machine=THERE)
    item = item_of()
    assert (item.state, item.taken_by) == (later.DUE_STATE, THERE)
    assert [call["to"] for call in comms.calls] == [["lead-x"]]
    looked(comms, after_s=26 * 3600)
    assert len(comms.calls) == 1


def test_takeover_sends_with_the_original_machine_offline(lists, looked):
    original = Comms(lambda key, to: Told(key, "trying"))
    put()
    put("another item on this machine", until=("B2",))
    finish(lists, "B2")
    finish(lists)
    looked(original)
    first = item_of().open_telling()
    assert first is not None and len(first.items) == 2

    other = Comms()
    looked(other, machine=THERE, after_s=25 * 3600)
    looked(other, machine=THERE, after_s=26 * 3600)
    assert len(other.calls) == 1 and other.calls[0]["to"] == ["lead-x"]
    assert other.calls[0]["key"] != tuple(first.key.split("/"))
    for item_id in ("D1", "D2"):
        item = item_of(item_id)
        assert item.taken_by == THERE and item.was_told(later.TOLD_DUE)
        assert item.tellings[0].outcome == later.CLOSED


def test_takeover_needs_every_wait_to_come_or_one_to_be_impossible(lists, looked):
    opening.open_round(f"{PROJ}/y", description="the other round", by="planner",
                       flow="fix")
    other = log.round_log(lists.parent.parent / "y")
    log.append(other, "stage.declared", {"id": "B1", "repo": PROJ, "branch": "other"},
               by="planner")
    put(until=("B3", f"{PROJ}/y:B1"), owner="kestrel")
    good = other.read_bytes()
    other.write_bytes(good + b"not json\n")
    finish(lists)
    comms = Comms()
    looked(comms, machine=THERE)
    looked(comms, machine=THERE, after_s=25 * 3600)
    assert comms.calls == [] and item_of().state == later.WAITING

    log.append(lists, "round.dropped", {}, by="planner")
    looked(comms, machine=THERE, after_s=26 * 3600)
    looked(comms, machine=THERE, after_s=51 * 3600)
    assert len(comms.calls) == 1 and item_of().why == later.NEVER


def test_takeover_counts_a_day_from_observing_the_renewed_wait(lists, looked):
    comms = Comms()
    put()
    finish(lists)
    looked(comms, machine=THERE)
    later.wait(PROJ, "D1", until=[f"{PROJ}/x:B2"], by="scout", machine=HERE)
    finish(lists, "B2")
    looked(comms, machine=THERE, after_s=25 * 3600)
    assert comms.calls == [] and item_of().state == later.WAITING
    looked(comms, machine=THERE, after_s=50 * 3600)
    assert len(comms.calls) == 1 and item_of().taken_by == THERE


def test_an_item_that_ends_between_two_tries_leaves_the_message(lists, looked):
    answers = iter([Told(None, "trying")])
    comms = Comms(lambda key, to: next(answers, Told(key, "sent", [Send("sent")])))
    put()
    put("the second one")
    finish(lists)
    looked(comms)
    first = comms.calls[0]
    assert "D1" in first["text"] and "D2" in first["text"]
    later.done(PROJ, "D1", record="comms:12", by="scout")
    looked(comms, after_s=60)
    assert len(comms.calls) == 2 and comms.calls[1]["key"] != first["key"]
    assert "D2" in comms.calls[1]["text"] and "D1 (" not in comms.calls[1]["text"]
    assert item_of("D2").was_told(later.TOLD_DUE)


def test_a_rebuilt_batch_has_a_fresh_key_in_the_same_second(lists, looked):
    answers = iter([Told(None, "trying")])
    comms = Comms(lambda key, to: next(answers, Told(key, "sent", [Send("sent")])))
    put()
    put("the second one")
    finish(lists)
    looked(comms)
    first = comms.calls[0]
    assert "- D1 (" in first["text"] and "- D2 (" in first["text"]
    later.wait(PROJ, "D2", until=[f"{PROJ}/x:B2"], by="scout", machine=HERE)
    looked(comms)
    assert len(comms.calls) == 2 and comms.calls[1]["key"] != first["key"]
    assert "- D1 (" in comms.calls[1]["text"] and "- D2 (" not in comms.calls[1]["text"]
    assert item_of("D1").was_told(later.TOLD_DUE)
    assert item_of("D2").state == later.WAITING and not item_of("D2").tellings
    looked(comms, after_s=60)
    assert len(comms.calls) == 2


def test_batches_fit_the_comms_cap_and_keep_each_items_full_text_on_the_list(
        lists, looked):
    max_length = pytest.importorskip("moxi_comms.record").MAX_CONTENT_LENGTH

    class BoundedComms(Comms):
        def tell(self, module, name, key, to, text, **options):
            limit = max_length - len(f"From {name} to {to[0]}\n")
            self.answer = (lambda key, to: Told(key, "sent", [Send("sent")])
                           if len(text) <= limit else
                           Told(key, "incomplete", [Send("refused", code="too-long")]))
            return super().tell(module, name, key, to, text, **options)

    comms = BoundedComms()
    words = ("a" * 8000, "b" * 8000, "c" * 28000, "short item")
    for text in words:
        put(text)
    finish(lists)
    for _ in words:
        before = len(comms.calls)
        looked(comms)
        assert len(comms.calls) - before <= 1
    for number, text in enumerate(words, 1):
        item_id = f"D{number}"
        bodies = [call["text"] for call in comms.calls if f"- {item_id} (" in call["text"]]
        assert len(bodies) == 1
        if len(text) > max_length:
            assert f"moxi rounds later list {PROJ}" in bodies[0]
        assert item_of(item_id).text == text and item_of(item_id).was_told(later.TOLD_DUE)


def test_an_unreadable_project_retries_its_alert_until_delivery(
        lists, looked, monkeypatch):
    from moxi_rounds import folders

    class RetryingComms(Comms):
        def __init__(self):
            super().__init__(lambda key, to: Told(key, "trying"))
            self.retries = []

        def retry_told(self, module, prefix=None):
            self.retries.append(prefix)
            self.kept[prefix] = Told(prefix, "sent", [Send("sent")])
            return (self.kept[prefix],)

    project_log = log.project_log(lists.parent.parent)
    put()
    home = folders.home(PROJ)
    monkeypatch.setattr(folders, "home", lambda *args: replace(home, lead="project-lead"))
    with project_log.open("ab") as fh:
        fh.write(b"not json\n")
    comms = RetryingComms()
    looked(comms)
    assert len(comms.calls) == 1 and comms.calls[0]["to"] == ["project-lead"]
    looked(comms)
    looked(comms)
    assert [call["key"] for call in comms.calls] == comms.retries
    assert comms.kept[comms.retries[0]].state == "sent"


def test_a_day_of_unread_counts_from_its_event_past_a_lost_memory(lists, looked):
    from moxi_rounds import later_look, paths

    comms = Comms()
    put()
    with lists.open("ab") as fh:
        fh.write(b"not json\n")
    looked(comms)
    assert "proj-a/x:B3" in item_of().unread and item_of().state == later.WAITING
    memory = paths.state_dir() / later_look.MEMORY_FILE
    memory.unlink()
    looked(comms, after_s=3600)
    assert item_of().state == later.WAITING
    memory.write_text('{"version": 0}')
    looked(comms, after_s=25 * 3600)
    item = item_of()
    assert (item.state, item.why) == (later.DUE_STATE, later.UNREAD_WHY)


def test_with_nobody_to_tell_it_says_so_and_reads_due(lists, looked, monkeypatch):
    from moxi_rounds import leads

    comms = Comms()
    put(target=PROJ, until=("round:proj-a/x",))
    log.append(lists, "round.closed", {}, by="lead")
    said = looked(comms)
    assert comms.calls == [] and item_of().state == later.DUE_STATE
    assert any("nobody to tell" in line for line in said)


def test_a_held_lock_leaves_the_mark_to_the_look_that_holds_it(lists, looked):
    from moxi import files

    from moxi_rounds import later_look, paths

    comms = Comms()
    put()
    finish(lists)
    with files.lock(paths.locks_dir() / later_look.LOCK_FILE):
        looked(comms)
        assert (paths.state_dir() / later_look.MARK_FILE).exists()
    assert comms.calls == []
    looked(comms)
    assert len(comms.calls) == 1
    assert not (paths.state_dir() / later_look.MARK_FILE).exists()


def test_the_look_never_fails_a_command_and_says_its_lines_on_stderr(lists, capsys,
                                                                     monkeypatch):
    from moxi_rounds import later_look

    def broken(ctx):
        ctx.say("later: proj-a D1 is due: a line of the look")
        raise RuntimeError("it broke")

    monkeypatch.setattr(later_look, "_pass", broken)
    code, out, err = run(capsys, "later", "add", f"{PROJ}/x", "tidy it", "--until", "B3")
    assert code == 0 and "D1" in out and "later:" not in out
    assert "a line of the look" in err and "the look stopped" in err
    code, out, err = run(capsys, "later", "list", PROJ, "--json")
    assert code == 0 and __import__("json").loads(out)


def test_the_tick_looks_before_any_switch_and_a_finish_only_marks(lists, monkeypatch):
    from moxi_rounds import driving, later_look, paths, starting

    seen = []
    monkeypatch.setattr(later_look, "look", lambda **options: seen.append(options))
    driving.drive_due()
    assert len(seen) == 1
    monkeypatch.setattr(starting, "after_finish", lambda *a, **k: [])
    monkeypatch.setattr(driving, "_quiet", lambda *a, **k: None)
    driving.after_finish(f"{PROJ}/x", "B3", by="lander")
    assert len(seen) == 1 and (paths.state_dir() / later_look.MARK_FILE).exists()


# -- what a landed build leaves ----------------------------------------------------------

def landed_item(owed="a run on the Mac", left=("B7.L2", "B7.L5")):
    fields = {"text": later.landed_text("B7", owed, left), "until": ["proj-a/x:B7"],
              "round": "proj-a/x"}
    return later.fold([added(**fields), event(2, later.DUE, id="D1", why=later.LANDED,
                                              reason="B7 landed")]).find("D1")


def test_a_landed_builds_item_names_what_is_owed_and_the_findings_left_for_later():
    item = landed_item()
    assert item.text == ("B7 landed. Its builder says this is still owed: a run on the "
                         "Mac. Its checker left B7.L2 and B7.L5 for later.")
    assert (item.state, later.is_landed(item)) == (later.DUE_STATE, True)
    assert landed_item(owed="", left=("B7.L2",)).text == (
        "B7 landed. Its checker left B7.L2 for later.")
    assert later.landed_entries(later.Listing(), "proj-a/x", "B7", owed="", left=(),
                                machine=HERE) == []
    held = later.Listing(items=(item,))
    assert later.landed_entries(held, "proj-a/x", "B7", owed="more", left=(),
                                machine=HERE) == []
    [add_, due] = later.landed_entries(held, "proj-a/x", "B8", owed="more", left=(),
                                       machine=HERE)
    assert (add_.fields["id"], due.fields["why"]) == ("D2", later.LANDED)


def test_the_message_of_a_landed_builds_item_says_small_faults_go_on_the_small_fix_list():
    from moxi_rounds import later_look

    told = [(later.TOLD_DUE, "B7 landed")]
    text = later_look.text_of(PROJ, "lead-x", [(landed_item(), told)], again=False,
                              first=None)
    assert "small-fix list, never on the put-off list" in text
    assert f"moxi rounds fix add {PROJ} NAME" in text
    assert "keeps its small faults elsewhere or keeps no such list" in text
    plain = later.fold([added()]).find("D1")
    assert "fix add" not in later_look.text_of(PROJ, "lead-x", [(plain, told)],
                                               again=False, first=None)
