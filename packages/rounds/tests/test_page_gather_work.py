"""The work one gather of the page's board does: the same board as reading every
round by walking its log for each answer, each log read once a gather and nothing of
that kept past it, no step for the board's listing, the reads of git and of module
settings at most `at_once.AT_MOST` at a time, and the fence's refusal and a closing
process across those threads."""

from __future__ import annotations

import gc
import os
import subprocess
import sys
import threading
import time
import types
import weakref
from collections import Counter
from pathlib import Path

import design_kit
import page_kit
import pytest
from page_kit import append, design, stage
from test_switch_landing import core

from moxi_rounds import (at_once, board, build_count, builds, decisions, findings,
                         finish_actions, folders, freezing, gitreads, index, listing, log,
                         needs, opening, right_now, stages, switches, timing)
from moxi_rounds import state as states
from moxi_rounds.errors import UnfencedTest

ph = pytest.importorskip("moxi_rounds.pagehandlers")

NEEDING = "kestrel/needing"
TALLY = "kestrel/tally"
BASE = "0" * 40


class Clock:
    def __init__(self):
        self.now_s = 1000.0

    def __call__(self) -> float:
        return self.now_s


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    """Each test logs each failure class anew, reads git afresh and reads every key
    of a switch as undeclared, its module's settings read by a stand-in that counts."""
    monkeypatch.setattr(ph, "_logged", set())
    monkeypatch.setattr(switches, "CORE", switches.Core(
        read=switches.read_key, timers=lambda module, name: []))
    shows: list[str] = []

    def show(module):
        shows.append(module)
        return "[]"

    monkeypatch.setattr(switches, "_show_module", show)
    gitreads._MEMO.clear()
    yield shows
    gitreads._MEMO.clear()


@pytest.fixture
def rich(tmp_path, capsys):
    """`page_kit`'s rounds (questions, waits, rulings, a dropped build, a closed round,
    a log that can't be read, and `osprey`'s open build git reads), and beside them:
    B2 of `billing-export` commissioned again after its drop, with switches keyed in
    two modules; `tally`, whose finished B1 has a later build; ten closed rounds for
    the strip and thirteen more, each a minute after the last; and `needing`, whose
    B1 needs tally's B1 and whose design cites a ruling of tally's. Returns the rounds
    folder."""
    rounds_dir = page_kit.seed(tmp_path / "notes")
    busy = rounds_dir / "billing-export"
    append(busy, "build.commissioned", stage="B2", repo="kestrel", branch="branch-b2",
           base=BASE, target="main", builder="builder-2", build="0123456789abcdee")
    for switch_id, key, at in (("N1", "rounds:a.one", "B3"), ("N2", "rounds:a.two", "B1"),
                               ("N3", "sessions:b.one", "B1")):
        append(busy, "switch.recorded", id=switch_id, key=key, how="turn it on",
               needs="lead", stage=at)
    append(busy, "switch.recorded", id="N4", what="a row in the table",
           how="fill it in", needs="lead", stage="B4")
    page_kit.seed_ruled_round(rounds_dir)
    append(rounds_dir / "tally", "build.commissioned", stage="B1", repo="kestrel",
           branch="branch-b1", base=BASE, target="main", builder="builder-1",
           build="00112233445566fe")
    page_kit.seed_older_ended_round(rounds_dir)
    for k in range(13):
        # Closed rounds each an act a minute after the last, the newest of the board,
        # their logs last written at that act: the strip reads them while one can hold
        # an act.
        name = f"kestrel/old-{k:02d}"
        opening.open_round(name, description="a placeholder round", by="planner",
                           flow="fix")
        round_dir = rounds_dir / f"old-{k:02d}"
        at_s = 4_000_000_000 + 60 * k
        at = log.stamp(at_s)
        log.append(log.round_log(round_dir), "stage.declared",
                   {"id": "B1", "repo": "kestrel", "branch": "branch-b1", "after": []},
                   by="lead", at=at)
        log.append(log.round_log(round_dir), "build.commissioned",
                   {"stage": "B1", "repo": "kestrel", "branch": "branch-b1", "base": BASE,
                    "target": "main", "builder": "builder-1", "build": "0123456789abcdef"},
                   by="lead", at=at)
        log.append(log.round_log(round_dir), "round.closed", {}, by="lead", at=at)
        os.utime(log.round_log(round_dir), ns=(at_s * 10**9, at_s * 10**9))
    opening.open_round(NEEDING, description="a round that needs another",
                       by="planner")
    design(rounds_dir / "needing", NEEDING,
           stage("B1") + f'needs = ["{TALLY}:B1"]\n' + stage("B2")
           + f'[[trace]]\nid = "{TALLY}:C1"\nas = "carried"\n')
    capsys.readouterr()
    return rounds_dir


def _value(board_: ph.Board) -> dict:
    """The board's value without when it was read, its mark without the word that is
    this board's own: how many boards that differ it has made is left."""
    value = board_.current()
    assert value["state"] == "up", value
    return {**{key: one for key, one in value.items() if key != "read_at"},
            "mark": value["mark"].removeprefix(f"{board_.start}.")}


def _round_logs(rounds_dir: Path) -> list[Path]:
    """The log of every round of both projects, each that can be read."""
    found = []
    for top in (rounds_dir, rounds_dir.parent.parent / "osprey-notes" / "rounds"):
        for one in sorted(top.iterdir()):
            path = log.round_log(one)
            if path.is_file() and one.name != "broken":
                found.append(path)
    return found


# -- what the walks gave, as this test keeps them -----------------------------------------

def walked_build_of(state, stage_id):
    found = None
    for event in state.history:
        if event.get("stage") != stage_id:
            continue
        if event["type"] == "build.commissioned":
            found = stages.BUILDING
        elif event["type"] == "build.dropped":
            found = None
        elif event["type"] == "finish.done":
            found = stages.FINISHED
    return found


def walked_finished(state, build):
    return any(event["type"] == "finish.done" and event.get("stage") == build.stage
               and findings.within(state, build, event.get("n"))
               for event in state.history)


def walked_of_build(state, build):
    keys = {f"{stage}.{one['id']}"
            for event in states.with_rereads(state)
            if event.get("type") == "verdict.recorded"
            and findings.within(state, build, event.get("n"))
            for stage, one in decisions.listed(event) if stage == build.stage}
    return tuple(one for one in decisions._of_round(state) if one.key in keys)


def walked_acts(part_):
    def names(event, stage):
        return event.get("stage") == stage or any(
            isinstance(event.get(key), str) and event[key].startswith(f"{stage}.")
            for key in ("id", "rules"))

    made = []
    every = builds._builds(part_.state.history)
    for one in every:
        later = [other.n for other in every if other.stage == one.stage and other.n > one.n]
        newest = None
        for event in part_.state.history:
            if event.get("n", 0) < one.n or (later and event.get("n", 0) >= min(later)):
                continue
            if names(event, one.stage) and event.get("type") != finish_actions.KEPT:
                newest = event
        if newest is not None:
            made.append({"build": one, "event": newest})
    return made


def walked_of_type(self, kind):
    return [event for event in self.history if event.get("type") == kind]


def walked_strip_closed(self, token, summaries, open_acts, on_closed, *, since):
    made = {}
    found = [entry for acts in open_acts for entry in acts]
    newest = sorted(summaries, key=lambda pair: (
        token.stat(log.round_log(pair[1].log_dir)) or (0, 0))[1], reverse=True)
    for _home, summary in newest:
        times = sorted((entry["act_at"] or "" for _when, entry, _build in found),
                       reverse=True)
        tenth = times[board.STRIP_SIZE - 1] if len(times) >= board.STRIP_SIZE else None
        stat = token.stat(log.round_log(summary.log_dir))
        if stat is None or (tenth is not None and ph._when(stat) < min(tenth, since)):
            break
        key = (stat, token.stat(token.config))
        kept = self.closed.get(summary.name)
        if kept is None or kept.key != key:
            try:
                part_ = ph._make(summary.name, token.settings, on_closed, read={})
            except Exception as exc:  # noqa: BLE001 - as the gather's own does
                ph._log_once(exc, "reading a closed round for the strip failed")
                continue
            kept = ph.Closed(key, tuple(board.strip_entries(part_)), ph._claims(part_),
                             part_.seen, board.day_acts(part_, since))
        made[summary.name] = kept
        found += kept.acts
    return made


def walking(monkeypatch) -> None:
    """Every answer worked out by walking the history each time it is asked, each log
    read each time a reader asks, and one part made after another."""
    monkeypatch.setattr(stages, "build_of", walked_build_of)
    monkeypatch.setattr(decisions, "finished", walked_finished)
    monkeypatch.setattr(decisions, "of_round", decisions._of_round)
    monkeypatch.setattr(decisions, "of_build", walked_of_build)
    monkeypatch.setattr(board, "acts", walked_acts)
    monkeypatch.setattr(timing._Reading, "_of_type", walked_of_type)
    monkeypatch.setattr(switches, "_fold", switches._folded)
    monkeypatch.setattr(builds, "builds", lambda state: builds._builds(state.history))
    monkeypatch.setattr(ph.Board, "_strip_closed", walked_strip_closed)
    monkeypatch.setattr(needs, "round_state", lambda path: states.fold(
        log.read_round(path)))
    monkeypatch.setattr(needs, "project_state", lambda path: states.fold(log.read(path)))
    monkeypatch.setattr(needs, "kept_summary", lambda key, path, read: read())
    monkeypatch.setattr(needs, "home", folders.home)
    monkeypatch.setattr(at_once, "AT_MOST", 1)


def _assert_kept_answers_are_the_walk_s(state) -> None:
    ids = {event.get("stage") for event in state.history if event.get("stage")}
    ids |= {one.id for one in state.stages}
    for stage_id in sorted(ids):
        assert stages.build_of(state, stage_id) == walked_build_of(state, stage_id)
    for build in builds._builds(state.history):
        assert decisions.finished(state, build) == walked_finished(state, build)
        assert decisions.of_build(state, build) == walked_of_build(state, build)
    assert decisions.of_round(state) == decisions._of_round(state)
    part_ = types.SimpleNamespace(state=state)
    assert board.acts(part_) == walked_acts(part_)
    assert builds.builds(state) == builds._builds(state.history)
    reading = timing._Reading(state, (), None, None)
    for kind in sorted({event.get("type") for event in state.history}):
        assert reading._first(kind) == next(
            (one.get("at") for one in walked_of_type(reading, kind)), None)
        for stage_id in [None, *sorted(ids)]:
            for after in (0, len(state.history) // 2):
                assert reading._events(kind, stage_id, after=after) == [
                    one for one in walked_of_type(reading, kind)
                    if one.get("n", 0) > after
                    and (stage_id is None or one.get("stage") == stage_id)]
    assert switches._fold(state) == switches._folded(state)


def test_every_kept_answer_is_the_walk_s_for_every_stage_of_every_round_as_it_folds(
        rich):
    logs = _round_logs(rich)
    assert len(logs) >= 15
    for path in logs:
        for state in states.folding(log.read_round(path)):
            # One state grows in place: what was kept at the last event is not reused.
            _assert_kept_answers_are_the_walk_s(state)


def test_one_more_event_or_another_history_gives_a_new_answer(rich):
    state = states.fold(log.read_round(log.round_log(rich / "billing-export")))
    assert stages.build_of(state, "B1") == stages.BUILDING
    finished_lines = [one for one in builds.builds(state) if one.stage == "B1"]
    assert not decisions.finished(state, finished_lines[-1])
    switches_before = switches._fold(state)
    n = state.history[-1]["n"] + 1
    state.history.append({"type": "finish.done", "stage": "B1", "n": n, "tip": "1" * 40,
                          "at": "2026-02-01T00:00:00Z"})
    assert stages.build_of(state, "B1") == stages.FINISHED
    assert decisions.finished(state, finished_lines[-1])
    reading = timing._Reading(state, (), None, None)
    assert reading._events("finish.done", "B1")[-1]["n"] == n
    state.history.append({"type": "switch.recorded", "id": "N9", "what": "a unit",
                          "how": "install it", "needs": "lead", "stage": "B1",
                          "n": n + 1, "at": "2026-02-01T00:00:00Z"})
    assert len(switches._fold(state)[0]) == len(switches_before[0]) + 1
    assert stages.build_of(state, "B1") == stages.FINISHED
    assert builds.builds(state) == builds._builds(state.history)
    # Another list as long, as a state with its history replaced holds.
    state.history = [*state.history[:-2], {"type": "build.dropped", "stage": "B1",
                                           "n": n, "at": "2026-02-01T00:00:00Z"},
                     state.history[-1]]
    assert stages.build_of(state, "B1") is None
    assert builds.builds(state) == builds._builds(state.history)


def test_each_build_s_decisions_and_act_are_its_own_lines_and_a_new_event_counts(rich):
    state = states.fold(log.read_round(log.round_log(rich / "tally")))
    first, second = builds.builds(state)
    assert (first.stage, second.stage) == ("B1", "B1")
    assert [one.key for one in decisions.of_build(state, first)] == ["B1.M1", "B1.M2"]
    assert decisions.of_build(state, second) == ()
    part_ = types.SimpleNamespace(state=state)
    before = board.acts(part_)
    assert [one["build"].n for one in before] == [first.n, second.n]
    n = state.history[-1]["n"]
    # A record of what a finish left behind is no act; a ruling on a decision is one.
    state.history.append({"type": "finish.kept", "stage": "B1", "n": n + 1,
                          "what": "branch", "where": "here", "why": "in use"})
    assert board.acts(part_) == before
    state.history.append({"type": "ruling.recorded", "id": "C99", "rules": "B1.M1=accept",
                          "n": n + 2, "at": "2026-02-01T00:00:00Z"})
    assert [one["event"]["n"] for one in board.acts(part_)] == [
        before[0]["event"]["n"], n + 2]
    state.history.append({"type": "verdict.recorded", "stage": "B1", "n": n + 3,
                          "at": "2026-02-01T00:00:00Z", "decisions": [
                              {"id": "M3", "text": "Tallies are kept.", "weight": "minor"}]})
    assert [one.key for one in decisions.of_build(state, second)] == ["B1.M3"]


def test_the_board_is_the_one_the_walks_make_first_after_a_log_grew_and_at_a_git_pass(
        rich, monkeypatch):
    clock = Clock()
    kept, walked = ph.Board(clock=clock), ph.Board(clock=clock)

    def both() -> None:
        found = _value(kept)
        with monkeypatch.context() as patched:
            walking(patched)
            assert _value(walked) == found

    both()
    # Every closed round whose log was written in the last day is read for the day's
    # acts as well as the strip's: the old rounds' logs are stamped after the clock's
    # now, so all of them are read, not only the strip's ten.
    assert [one for one in kept.closed if one.startswith("kestrel/old-")] == [
        f"kestrel/old-{k:02d}" for k in range(12, -1, -1)]
    append(rich / "billing-export", "check.ran", stage="B1", step="check",
           commit=page_kit.TIP, argv=["false"], exit_code=1, duration_s=1.0,
           output="/scratch/check-3.log")
    append(rich / "tally", "build.dropped", stage="B1")
    both()
    clock.now_s += ph.GIT_PASS_S
    both()
    assert kept.gathers == walked.gathers == 3


def test_a_build_and_a_design_turn_quiet_with_no_new_event(rich, monkeypatch):
    clock = Clock()
    board_ = ph.Board(clock=clock)
    first = _value(board_)["doing"]
    assert {one["stage"] for one in first} >= {None, "B1", "B2"}
    assert {one["place"] for one in first} == {right_now.RUNNING}
    made: list[str] = []
    real = ph._make
    monkeypatch.setattr(ph, "_make", lambda name, *args, **kwargs: (
        made.append(name), real(name, *args, **kwargs))[1])

    def places_after(hours: float) -> set[str]:
        at_s = time.time() + hours * 3600
        monkeypatch.setattr(ph.log, "stamp",
                            lambda when_s=None: stamp(at_s if when_s is None else when_s))
        clock.now_s += ph.GIT_PASS_S
        found = _value(board_)["doing"]
        # Only the place moved: what each is doing, and since when, is as it was.
        assert [{**one, "place": None} for one in found] == [
            {**one, "place": None} for one in first]
        return {one["place"] for one in found}

    stamp = log.stamp
    assert places_after(build_count.QUIET_HOURS - 1) == {right_now.RUNNING}
    assert places_after(build_count.QUIET_HOURS) == {right_now.STUCK}
    assert made == []


# -- each read once a gather ---------------------------------------------------------------

@pytest.fixture
def counted(monkeypatch):
    """The reads of the gather's block that gave an answer, by what was read and its
    path: each round's fold, each project's fold, each index summary and each needed
    round's read. A read that failed is not kept, so it is read again when asked."""
    found: Counter = Counter()
    real_round, real_project, real_index = log.read_round, log.read, index._read

    def read_round(path, *args, **kwargs):
        events = real_round(path, *args, **kwargs)
        if needs.in_block():
            found[("round", str(path))] += 1
        return events

    def read(path, *args, **kwargs):
        events = real_project(path, *args, **kwargs)
        if needs.in_block() and Path(path).name == log.project_log(Path(path).parent).name:
            found[("project", str(path))] += 1
        return events

    def read_index(conn, project, slug, rounds_dir, *args, **kwargs):
        summary = real_index(conn, project, slug, rounds_dir, *args, **kwargs)
        if needs.in_block() and summary.unreadable is None:
            found[("summary", project, slug)] += 1
        return summary

    monkeypatch.setattr(log, "read_round", read_round)
    monkeypatch.setattr(log, "read", read)
    monkeypatch.setattr(index, "_read", read_index)
    return found


def _let_go(block) -> bool:
    """Whether the block, if anything still holds it, keeps nothing it read."""
    return block is None or not (block.needed or block.folds or block.summaries)


def test_each_log_is_read_once_a_gather(rich, counted, monkeypatch):
    blocks: list = []
    real = needs._Block

    def block(*args, **kwargs):
        made = real(*args, **kwargs)
        blocks.append(weakref.ref(made))
        return made

    monkeypatch.setattr(needs, "_Block", block)
    board_ = ph.Board(clock=Clock())
    _value(board_)
    rounds = {key[1] for key in counted if key[0] == "round"}
    assert str(log.round_log(rich / "billing-export")) in rounds
    assert str(log.round_log(rich / "tally")) in rounds  # needed and cited only
    assert {key[0] for key in counted} == {"round", "project", "summary"}
    assert all(count == 1 for count in counted.values()), [
        key for key, count in counted.items() if count > 1]
    assert needs._READS.get() is None and needs._HOMES.get() is None
    gc.collect()
    assert len(blocks) == 1 and _let_go(blocks[0]())
    # One log grew: the next gather reads it, and nothing it read the gather before.
    counted.clear()
    append(rich / "tally", "build.dropped", stage="B1")
    _value(board_)
    assert counted[("round", str(log.round_log(rich / "tally")))] == 1
    assert all(count == 1 for count in counted.values())


def test_nothing_of_the_block_is_kept_after_a_gather_that_raised(rich, monkeypatch):
    blocks: list = []
    real = needs._Block

    def block(*args, **kwargs):
        made = real(*args, **kwargs)
        blocks.append(weakref.ref(made))
        return made

    def fails(*args, **kwargs):
        raise RuntimeError("the listing broke")

    monkeypatch.setattr(needs, "_Block", block)
    monkeypatch.setattr(listing, "waiting", fails)
    value = ph.Board(clock=Clock()).current()
    assert value["state"] == "error" and "the listing broke" in value["detail"]
    assert needs._READS.get() is None and needs._HOMES.get() is None
    gc.collect()
    assert len(blocks) == 1 and _let_go(blocks[0]())


def test_a_read_outside_the_block_is_read_each_time(rich, counted):
    path = log.round_log(rich / "tally")
    first = needs.round_state(path)
    assert needs.round_state(path) is not first
    with needs.reading():
        assert needs.round_state(path) is needs.round_state(path)
    assert counted == Counter({("round", str(path)): 1})


# -- no step for the board's listing ---------------------------------------------------------

def test_the_board_s_listing_asks_for_no_step_and_the_command_s_has_it(rich, monkeypatch):
    asked: list[str] = []
    real = listing._step

    def step(summary, *args, **kwargs):
        asked.append(summary.name)
        return real(summary, *args, **kwargs)

    monkeypatch.setattr(listing, "_step", step)
    _value(ph.Board(clock=Clock()))
    assert asked == []
    found = {one.name: one.step for one in listing.rounds().rounds
             if one.unreadable is None}
    assert found[page_kit.BUSY] is not None and found[NEEDING] is not None
    assert page_kit.BUSY in asked


# -- at most eight at once -----------------------------------------------------------------

@pytest.fixture
def many_git(rich, tmp_path):
    """Twelve more rounds of `osprey`, each with B1's build open, which git reads."""
    notes = tmp_path / "osprey-notes" / "rounds"
    base = page_kit.git(Path.home() / "roots" / "osprey", "rev-parse", "main")
    for k in range(12):
        name = f"osprey/nest-{k:02d}"
        opening.open_round(name, description="a nest", by="planner", flow="small")
        (notes / f"nest-{k:02d}" / "design.md").write_text(design_kit.with_rows(
            design_kit.with_round_line("# A design\n\n```toml rounds\n"
                                       + stage("B1", "osprey") + "```\n")),
            encoding="utf-8")
        freezing.freeze(name, by="lead")
        append(notes / f"nest-{k:02d}", "build.commissioned", stage="B1", repo="osprey",
               branch="branch-b1", base=base, target="main", builder="builder-2",
               build=f"{k:016x}", worktree=f"/w/nest-{k}-B1")
    return rich


def test_git_is_read_by_up_to_eight_at_once_and_the_board_is_the_one_read(many_git,
                                                                          monkeypatch):
    lock = threading.Lock()
    now, most, calls = [0], [0], [0]
    full = threading.Event()
    real = gitreads.Git.answer

    def answer(self, *args, **kwargs):
        with lock:
            now[0] += 1
            calls[0] += 1
            most[0] = max(most[0], now[0])
            if now[0] > at_once.AT_MOST:
                full.set()
        try:
            # Each read waits for more to join it, so as many as may are in at once.
            full.wait(0.2)
            return real(self, *args, **kwargs)
        finally:
            with lock:
                now[0] -= 1

    monkeypatch.setattr(gitreads.Git, "answer", answer)
    found = _value(ph.Board(clock=Clock()))
    assert calls[0] > at_once.AT_MOST
    assert 1 < most[0] <= at_once.AT_MOST == 8
    gitreads._MEMO.clear()
    with monkeypatch.context() as patched:
        patched.setattr(at_once, "AT_MOST", 1)
        most[0] = 0
        assert _value(ph.Board(clock=Clock())) == found
        assert most[0] == 1


def test_each_module_s_settings_are_read_once_a_gather(rich, fresh):
    board_ = ph.Board(clock=Clock())
    _value(board_)
    assert sorted(fresh) == ["rounds", "sessions"]
    fresh.clear()
    append(rich / "billing-export", "check.ran", stage="B1", step="check",
           commit=page_kit.TIP, argv=["false"], exit_code=1, duration_s=1.0,
           output="/scratch/check-3.log")
    _value(board_)
    assert sorted(fresh) == ["rounds", "sessions"]


def test_the_fence_s_refusal_in_a_thread_reaches_the_asker(rich, monkeypatch):
    real = ph._make
    threads: set[str] = set()

    def make(name, *args, **kwargs):
        threads.add(threading.current_thread().name)
        if name == NEEDING:
            raise UnfencedTest("a process outside the fence")
        return real(name, *args, **kwargs)

    monkeypatch.setattr(ph, "_make", make)
    with pytest.raises(UnfencedTest):
        ph.Board(clock=Clock()).current()
    assert threads == {"rounds read"}
    outcomes = at_once.each([lambda: 1, lambda: (_ for _ in ()).throw(
        UnfencedTest("refused")), lambda: 3])
    assert outcomes[0].get() == 1 and outcomes[2].get() == 3
    with pytest.raises(UnfencedTest):
        outcomes[1].get()


def test_the_fence_s_refusal_reading_a_module_s_settings_reaches_the_asker(monkeypatch):
    def show(module):
        if module == "sessions":
            raise UnfencedTest("a process outside the fence")
        return "[]"

    monkeypatch.setattr(switches, "_show_module", show)
    with switches.one_show_per_module(), pytest.raises(UnfencedTest):
        switches.read_shows(["rounds", "sessions", "notes"])


_HELD = """
import sys, threading
from moxi_rounds import at_once
started = threading.Event()
def held():
    started.set()
    threading.Event().wait()
threading.Thread(target=lambda: at_once.each([held, held, held]), daemon=True).start()
started.wait(60)
print("closing", flush=True)
"""


def test_a_process_ending_while_a_read_is_held_ends(tmp_path):
    done = subprocess.run([sys.executable, "-c", _HELD], capture_output=True, text=True,
                          timeout=120, cwd=tmp_path, check=False)
    assert (done.returncode, done.stdout) == (0, "closing\n"), done.stderr
