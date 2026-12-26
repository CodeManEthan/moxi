"""The times of a round's builds as the index keeps them and the board serves them
(`build_times`): each build's stretches, its landing and the check before it, the
round's spans, an ended round's ends, and the usual time of each part of a build."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta, timezone

import pytest
from test_board import (ROUND, append, build_verdict, commission, kit, part, question,  # noqa: F401
                        ran, seen_of, stage, verified)

from moxi_rounds import (board, build_count, build_times, ci_times, flows, log, render_step,
                         session_work, state, stretches, usual_time)
from moxi_rounds.stretches import Stretch

START_S = 1_780_000_000
HOUR_S = 3600
TIP = "1" * 40
BUILDER = usual_time.builder_role(flows.BUILT_IN["full"])


def at(n: float) -> str:
    return log.stamp(START_S + n * HOUR_S)


def folded(*given, flow="full") -> state.State:
    """A round's state on the built-in flow `flow`, its records one an hour from its
    opening; a record may set its own `at`."""
    opened = {"type": "round.opened", "description": "a placeholder round", "flow": flow,
              "steps": flows.BUILT_IN[flow]}
    return state.fold([{"v": 1, "n": n, "at": at(n), "actor": "lead", **one}
                       for n, one in enumerate((opened, *given))])


#: A build that is claimed, handed in, checked by a run of half an hour, reported on,
#: queued and landed, one record an hour.
LANDED = (
    {"type": "build.commissioned", "stage": "B1", "build": "b-1"},
    {"type": "build.claimed", "stage": "B1", "build": "b-1", "role": BUILDER},
    {"type": "build.handed_in", "stage": "B1", "state": "done", "tip": TIP},
    {"type": "check.ran", "stage": "B1", "step": "check", "exit_code": 0, "commit": TIP,
     "duration_s": HOUR_S // 2},
    {"type": "verdict.recorded", "stage": "B1", "kind": "build", "verdict": "publishable",
     "head": TIP},
    {"type": "queue.join", "stage": "B1", "tip": TIP},
    {"type": "queue.landed", "stage": "B1", "tip": TIP, "batch": "b1"},
)


def kept(found: state.State) -> dict:
    return dict(build_times.items(found))


# -- kept --------------------------------------------------------------------------------

def test_a_landed_build_keeps_its_stretches_its_landing_and_the_check_before_it():
    found = kept(folded(*LANDED))
    assert found == {"1": {
        "stage": "B1",
        "parts": [[stretches.TO_BUILD, at(1), at(2)], [stretches.BUILDING, at(2), at(3)],
                  [stretches.TO_CHECK, at(3), at(3.5)], [stretches.CHECKING, at(3.5), at(4)],
                  [stretches.WAITED_AND_CHECKED, at(4), at(5)],
                  [stretches.MERGING, at(5), at(7)]],
        "started_at": at(2), "landed_at": at(7), "checked_at": at(4)}}
    one = build_times.from_item("1", found["1"])
    assert (one.started_at, one.took_s()) == (at(2), 5 * HOUR_S)
    assert [one.part_s(part) for part in build_times.PARTS] == [
        HOUR_S, HOUR_S // 2, HOUR_S // 2, None, 3 * HOUR_S]


def test_waiting_to_be_merged_starts_at_the_newest_passing_check_of_the_landed_tip():
    """A failed run, a run at another commit and one after the landing count for nothing."""
    late = {"type": "check.ran", "stage": "B1", "step": "check", "exit_code": 0,
            "commit": TIP, "at": at(20)}
    given = [*LANDED[:5],
             {"type": "check.ran", "stage": "B1", "step": "check", "exit_code": 1,
              "commit": TIP},
             {"type": "check.ran", "stage": "B1", "step": "check", "exit_code": 0,
              "commit": "2" * 40},
             *LANDED[5:]]
    assert kept(folded(*given))["1"]["checked_at"] == at(4)
    landed = kept(folded(*given, late))["1"]
    assert (landed["landed_at"], landed["checked_at"]) == (at(9), at(4))


def test_a_build_that_lands_with_no_passing_check_has_no_merge_wait():
    found = kept(folded(*LANDED[:3], *LANDED[4:]))["1"]
    assert found["landed_at"] == at(6) and found["checked_at"] is None
    assert build_times.from_item("1", found).part_s(stretches.MERGING) is None


@pytest.mark.parametrize("position", [2, 3, 4])
def test_an_unreadable_check_of_the_landed_tip_leaves_the_readable_history(position):
    readable = [{**one, "at": at(n)} for n, one in enumerate(LANDED, start=1)]
    bad = {**LANDED[3], "at": "yesterday"}
    left = kept(folded(*readable[:position], bad, *readable[position:]))["1"]
    assert left == kept(folded(*readable))["1"]
    assert (left["checked_at"], left["landed_at"]) == (at(4), at(7))


@pytest.mark.parametrize("builder_claims", [[], ["new-builder"], ["new-builder"] * 2])
def test_the_build_clock_starts_at_its_first_claim_in_the_builder_role(builder_claims):
    claim = LANDED[1]
    changed_flow = {"type": "flow.changed", "flow": "assigned",
                    "steps": [{**one, "by": "new-builder"} if one.get("step") == "build"
                              else one for one in flows.BUILT_IN["full"]]}
    found = kept(folded(
        LANDED[0], {**claim, "role": "checker"}, changed_flow, claim,
        *({**claim, "role": role} for role in builder_claims), LANDED[-1]))
    one = build_times.from_item("1", found["1"])
    start = 5 if builder_claims else 1
    assert one.started_at == at(start)
    assert one.took_s() == (5 + len(builder_claims) - start) * HOUR_S


def test_a_finish_lands_a_build_with_no_queue():
    finished = {"type": "finish.done", "stage": "B1", "tip": TIP}
    found = kept(folded(*LANDED[:5], finished))["1"]
    assert (found["landed_at"], found["checked_at"]) == (at(6), at(4))


def test_an_open_or_dropped_build_has_no_landing():
    dropped = {"type": "build.dropped", "stage": "B1"}
    assert kept(folded(*LANDED[:4]))["1"]["landed_at"] is None
    assert kept(folded(*LANDED[:4], dropped))["1"]["landed_at"] is None
    assert kept(folded(*LANDED[:4]))["1"]["parts"][-1][2] is None


def test_only_an_ended_round_keeps_when_it_opened_and_its_ends_come_from_its_items():
    assert build_times.ROUND_ITEM not in kept(folded(*LANDED))
    closed = folded(*LANDED, {"type": "round.closed"})
    found = kept(closed)
    assert found[build_times.ROUND_ITEM] == {"opened_at": at(0)}
    assert build_times.ends(found.items(), at(8)) == {"from_at": at(0), "to_at": at(7)}
    # Where nothing landed, its end.
    nothing = kept(folded({"type": "round.closed"}))
    assert build_times.ends(nothing.items(), at(1)) == {"from_at": at(0), "to_at": at(1)}


def test_the_last_landing_is_the_later_instant_across_offsets():
    early = ci_times.when(at(7)).astimezone(timezone(timedelta(hours=8)))
    late = ci_times.when(at(8)).astimezone(timezone(timedelta(hours=-8)))
    found = kept(folded(
        *LANDED[:-1], {**LANDED[-1], "at": early.isoformat()},
        {**LANDED[0], "stage": "B2", "at": at(6)},
        {**LANDED[-1], "stage": "B2", "at": late.isoformat()},
        {"type": "round.closed", "at": at(10)}))
    assert [found[key]["landed_at"] for key in ("1", "8")] == [at(7), at(8)]
    assert build_times.ends(found.items(), at(10))["to_at"] == at(8)


def test_a_build_whose_times_do_not_read_has_no_item():
    found = folded(*LANDED[:2], {"type": "build.handed_in", "stage": "B1", "state": "done",
                                 "at": "yesterday"})
    assert kept(found) == {}


# -- the round's spans -------------------------------------------------------------------

def test_the_design_lasts_until_its_first_passed_check_or_first_commission():
    passed = {"type": "verdict.recorded", "kind": "design", "pass": "full",
              "verdict": "publishable", "design": 1}
    failed = {**passed, "verdict": "fold-first"}
    [design] = build_times.spans(folded(failed, passed, LANDED[0]))
    assert design == {"part": build_times.DESIGN, "id": None, "from_at": at(0),
                      "to_at": at(2), "blocks": []}
    [design] = build_times.spans(folded(failed, LANDED[0], passed))
    assert design["to_at"] == at(2)
    [design] = build_times.spans(folded(failed))
    assert design["to_at"] is None


def asked(id_: str, blocks=("B1",)):
    return {"type": "question.asked", "id": id_, "text": "Which way?", "from": "ptr",
            "blocks": list(blocks), "state": "open", "asked_by": "lead", "asked_at": at(1)}


def test_each_ask_lasts_from_when_it_was_put_until_it_closed():
    ruled = {"type": "ruling.recorded", "id": "C1", "question": "Q1", "rules": "Q1",
             "state": "ruled", "text": "This way."}
    found = build_times.spans(folded(asked("Q1"), asked("Q2", ()), ruled))
    assert found[1:] == [
        {"part": build_times.QUESTION, "id": "Q1", "from_at": at(1), "to_at": at(3),
         "blocks": ["B1"]},
        {"part": build_times.QUESTION, "id": "Q2", "from_at": at(1), "to_at": None,
         "blocks": []}]


def test_a_question_keeps_each_scope_across_changes_closing_and_reopening():
    changed = {"type": "question.changed", "id": "Q1"}
    found = build_times.spans(folded(
        asked("Q1", ()), {**changed, "blocks": ["B2"]},
        {**changed, "blocks": ["B1"]}, {**changed, "blocks": "none"},
        {**changed, "state": "withdrawn"}, {**changed, "blocks": "all"},
        {**changed, "state": "open"}))
    assert [(one["from_at"], one["to_at"], one["blocks"]) for one in found[1:]] == [
        (at(1), at(2), []), (at(2), at(3), ["B2"]), (at(3), at(4), ["B1"]),
        (at(4), at(5), []), (at(7), None, ["all"])]


def test_a_question_keeps_the_scope_a_ruling_changed_until_it_is_taken_back():
    narrowed = {"type": "ruling.recorded", "id": "C1", "question": "Q1", "blocks": ["B1"]}
    revoked = {"type": "ruling.recorded", "id": "C2", "revokes": "C1"}
    found = build_times.spans(folded(
        asked("Q1", ("B1", "B2")), narrowed, revoked))
    assert [(one["from_at"], one["to_at"], one["blocks"]) for one in found[1:]] == [
        (at(1), at(2), ["B1", "B2"]), (at(2), at(3), ["B1"]),
        (at(3), None, ["B1", "B2"])]


def test_a_question_declared_in_the_design_blocks_from_the_freeze():
    frozen = {"type": "design.frozen", "version": 1, "added": {"questions": ["Q1"]},
              "declared": {"question": [{"id": "Q1", "text": "Which way?"}]}}
    found = build_times.spans(folded(frozen))
    assert [(one["from_at"], one["to_at"], one["blocks"]) for one in found[1:]] == [
        (at(1), None, ["all"])]


# -- served ------------------------------------------------------------------------------

@pytest.fixture
def waits_to_finish(kit):  # noqa: F811
    """A round whose B1 passed everything before its finish."""
    round_dir = kit()
    verified(round_dir, stage("B1"), stage("B2"), question("Q1", '["B1"]'))
    commission(round_dir)
    build_verdict(round_dir, "publishable")
    ran(round_dir)
    append(round_dir, "verdict.recorded", stage="B1", kind="step", step="render",
           verdict="publishable", head=TIP)
    return round_dir


ASKS = board.Items(questions=("Q1",))


@pytest.mark.parametrize("owed", [None, "check", "verify-build", "render"])
def test_a_line_s_times_end_in_the_step_its_build_is_doing(waits_to_finish, owed):
    """Each of the three steps the board says is unsettled alone, while the log calls
    it passed, names the wait going on on the line as in `doing`; the index keeps only
    what the log gives."""
    seen = seen_of("B1")
    if owed == "check":
        seen = seen_of("B1", check=("new-check",))
    if owed == "verify-build":
        seen["B1"] = replace(seen["B1"], since=("2" * 40,))
    if owed == "render":
        seen = seen_of("B1", render=render_step.Owed(owed=True, why="a page changed"))
    made = part(seen=seen)
    assert {name for name in stretches.STEP_OF.values()
            if not made.step(name, "B1").settled} == ({owed} if owed else set())
    value = board.round_value(made, board.columns([made.state.steps]), ASKS, step=None,
                              counts={})
    times = [one["times"] for one in value["lines"] if one["stage"] == "B1"]
    [held] = session_work.of_part(made, ASKS).builds
    expected = stretches.TO_CHECK if owed else stretches.MERGING
    assert times and all(one[-1] == {"part": expected, "from_at": held.facts.since_at,
                                     "to_at": None} for one in times)
    assert held.facts.step == expected
    [n] = [one.n for one in build_count.builds_of(ROUND, made.state.history)[0]]
    item = dict(build_times.items(made.state))[str(n)]
    assert item["parts"][-1][0] == stretches.MERGING and item["parts"][-1][2] is None


def test_a_line_with_no_build_has_no_times(waits_to_finish):
    made = part(seen=seen_of("B1"))
    value = board.round_value(made, board.columns([made.state.steps]), ASKS, step=None,
                              counts={})
    assert [one["times"] for one in value["lines"] if one["stage"] == "B2"] in ([], [[]])
    assert all(isinstance(one["times"], list) for one in value["lines"])
    assert value["spans"][0]["part"] == build_times.DESIGN


def test_the_stretches_are_walked_once_for_a_round(waits_to_finish, monkeypatch):
    made = part(seen=seen_of("B1"))
    calls = []
    real = stretches.by_build
    monkeypatch.setattr(stretches, "by_build", lambda history: calls.append(1) or real(history))
    board.round_value(made, board.columns([made.state.steps]), ASKS, step=None, counts={})
    session_work.of_part(made, ASKS)
    assert calls == [1]


# -- the usual times ---------------------------------------------------------------------

def built(n: int, *, landed_h: float, building_h: float = 1, fixing_h: float = 0,
          unsure: bool = False, checked: bool = True) -> build_times.Kept:
    """A landed build: claimed at its start, built for `building_h`, fixed for
    `fixing_h`, checked for an hour, then waiting to be merged for an hour."""
    start = landed_h - building_h - fixing_h - 2
    parts = [Stretch(stretches.TO_BUILD, at(start - 1), at(start)),
             Stretch(stretches.BUILT_AND_CHECKED if unsure else stretches.BUILDING,
                     at(start), at(start + building_h))]
    if fixing_h:
        parts += [Stretch(stretches.TO_FIX, at(start + building_h),
                          at(start + building_h + fixing_h / 2)),
                  Stretch(stretches.FIXING, at(start + building_h + fixing_h / 2),
                          at(start + building_h + fixing_h))]
    parts += [Stretch(stretches.CHECKING, at(landed_h - 2), at(landed_h - 1)),
              Stretch(stretches.MERGING, at(landed_h - 1), at(landed_h))]
    return build_times.Kept("B1", n, tuple(parts), at(landed_h),
                            at(landed_h - 1) if checked else None, at(start))


def parts_of(entry: dict) -> dict:
    return {one["part"]: (one["s"], one["builds"]) for one in entry["parts"]}


def test_each_part_is_the_middle_value_of_the_builds_that_went_through_it():
    given = [built(n, landed_h=100 + n, building_h=n, fixing_h=2 if n < 2 else 0)
             for n in range(1, 8)]
    found = build_times.usual(("wren", one) for one in given)["all"]
    assert (found["builds"], found["needed"]) == (7, build_times.NEEDED)
    assert found["took_s"] == (4 + 2) * HOUR_S
    assert parts_of(found) == {
        stretches.BUILDING: (4 * HOUR_S, 7), stretches.TO_CHECK: (None, 0),
        stretches.CHECKING: (HOUR_S, 7), stretches.FIXING: (None, 1),
        stretches.MERGING: (HOUR_S, 7)}


def test_a_value_needs_five_builds():
    four = [built(n, landed_h=10 * n) for n in range(4)]
    found = build_times.usual(("wren", one) for one in four)["all"]
    assert found["took_s"] is None and found["builds"] == 4
    assert all(one["s"] is None for one in found["parts"])
    five = build_times.usual(("wren", one) for one in [*four, built(9, landed_h=90)])["all"]
    assert five["took_s"] == 3 * HOUR_S


def test_only_the_newest_forty_landed_builds_count():
    old = [built(n, landed_h=n, building_h=50) for n in range(10)]
    new = [built(n, landed_h=1000 + n) for n in range(10, 50)]
    found = build_times.usual(("wren", one) for one in [*old, *new])["all"]
    assert found["builds"] == build_times.NEWEST
    assert parts_of(found)[stretches.BUILDING][0] == HOUR_S


def test_the_newest_sample_orders_landing_instants_across_offsets():
    boundary = at(100)
    later = ci_times.when(boundary) + timedelta(microseconds=1)
    recent = [built(n, landed_h=100 + n, unsure=True) for n in range(1, 40)]
    older = replace(built(41, landed_h=100, unsure=True), landed_at=boundary)
    newest_of_the_tie = replace(built(42, landed_h=100), landed_at=later.astimezone(
        timezone(timedelta(hours=-12))).isoformat())
    found = build_times.usual(
        ("wren", one) for one in [*recent, older, newest_of_the_tie])["all"]
    assert found["builds"] == build_times.NEWEST
    assert parts_of(found)[stretches.BUILDING] == (None, 1)


def test_a_stretch_named_for_what_is_known_counts_in_no_part():
    given = [built(n, landed_h=10 * n, unsure=n % 2 == 0) for n in range(1, 11)]
    found = build_times.usual(("wren", one) for one in given)["all"]
    assert parts_of(found)[stretches.BUILDING] == (HOUR_S, 5)
    assert found["builds"] == 10


def test_a_build_that_did_not_land_or_has_no_check_counts_as_far_as_it_is_known():
    given = [built(n, landed_h=10 * n, checked=n > 2) for n in range(1, 8)]
    open_ = build_times.Kept("B2", 99, (Stretch(stretches.BUILDING, at(0), None),))
    found = build_times.usual(("wren", one) for one in [*given, open_])["all"]
    assert found["builds"] == 7
    assert parts_of(found)[stretches.MERGING] == (HOUR_S, 5)


def test_the_usual_times_are_by_project_and_for_all_together():
    given = [("wren", built(n, landed_h=10 * n)) for n in range(5)]
    given += [("finch", built(n, landed_h=10 * n + 5, building_h=3)) for n in range(5)]
    found = build_times.usual(given)
    assert sorted(found["by_project"]) == ["finch", "wren"]
    assert parts_of(found["by_project"]["wren"])[stretches.BUILDING][0] == HOUR_S
    assert parts_of(found["by_project"]["finch"])[stretches.BUILDING][0] == 3 * HOUR_S
    assert found["all"]["builds"] == 10


def test_no_builds_say_nothing():
    found = build_times.usual(())
    assert found == {"all": {"builds": 0, "needed": build_times.NEEDED, "took_s": None,
                             "parts": [{"part": one, "s": None, "builds": 0}
                                       for one in build_times.PARTS]},
                     "by_project": {}}


def test_kept_builds_read_back_from_the_index_as_they_were_written():
    found = kept(folded(*LANDED, {"type": "round.closed"}))
    made = [build_times.from_item(key, body) for key, body in found.items()]
    assert made[0] is None
    assert made[1] == build_times.Kept(
        "B1", 1, tuple(Stretch(*one) for one in found["1"]["parts"]), at(7), at(4), at(2))
