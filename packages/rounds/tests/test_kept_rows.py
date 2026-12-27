"""The board's kept rows: each names every answer its making used, a row is made again
only when one of them differs, and the board after each kind of change equals the one a
new board makes from nothing."""

from __future__ import annotations

import asyncio
import gc
import json
import os
import sys
import threading
import time
import weakref
from pathlib import Path

import page_kit
import pytest
import test_drift_trial as trial_kit
from page_kit import append
from test_drift_trial import configure, ready, repo, round_dir  # noqa: F401
from test_page_gather_work import NEEDING, TALLY, Clock, fresh, rich  # noqa: F401

from moxi_rounds import (at_once, board, build_count, by_name, checking, folders,
                         gitreads, kept_rows, leads, log, open_builds, opening, queue_file,
                         step_workers, stretches, switches, trial)
from moxi_rounds import state as states

ph = pytest.importorskip("moxi_rounds.pagehandlers")

BUSY = page_kit.BUSY
SMALL = page_kit.SMALL
#: A second round that needs tally's B1 and cites its ruling, as `needing` does.
ALSO = "kestrel/also-needing"


@pytest.fixture
def kit(rich):
    """`rich`, with a second round that shares `needing`'s read of tally."""
    opening.open_round(ALSO, description="another round that needs tally",
                       by="planner")
    page_kit.design(rich / "also-needing", ALSO,
                    page_kit.stage("B1") + f'needs = ["{TALLY}:B1"]\n'
                    + f'[[trace]]\nid = "{TALLY}:C1"\nas = "carried"\n')
    return rich


def _plain(value: dict) -> dict:
    return {key: one for key, one in value.items() if key not in ("read_at", "mark")}


def _same(board_: ph.Board, clock: Clock, made: list | None = None) -> dict:
    """The kept board's value, asserted equal to a new board's made now; the rows the
    new board makes are left out of `made`."""
    kept = board_.current()
    assert kept["state"] == "up", kept
    had = None if made is None else len(made)
    new = ph.Board(clock=Clock()).current()
    if made is not None:
        del made[had:]
    assert _plain(kept) == _plain(new)
    return kept


@pytest.fixture
def made(monkeypatch):
    """The rounds whose row a gather made, in order."""
    names: list[str] = []
    real = kept_rows.make

    def make(name, *args, **kwargs):
        names.append(name)
        return real(name, *args, **kwargs)

    monkeypatch.setattr(kept_rows, "make", make)
    return names


# -- nothing used goes unrecorded --------------------------------------------------------

def test_every_file_a_row_read_is_on_its_list(kit, monkeypatch):
    """Each file opened, and each folder listed, while a row is made is on that row's
    list, also when it was read once for several rows."""
    opened: dict[str, set[str]] = {}
    lock = threading.Lock()
    rounds_dir = str(kit.parent)

    def hook(event, args):
        found = kept_rows.current()
        if found is None or event not in ("open", "os.listdir", "os.scandir"):
            return
        given = args[0] if args else None
        if not isinstance(given, (str, bytes, os.PathLike)):
            return
        path = os.path.abspath(os.fsdecode(given))
        if path.startswith(rounds_dir):
            with lock:
                opened.setdefault(id(found), set()).add(path)

    sys.addaudithook(hook)
    recorders: dict[int, kept_rows.Recorder] = {}
    real = kept_rows.Recorder.__init__

    def init(self):
        real(self)
        recorders[id(self)] = self

    monkeypatch.setattr(kept_rows.Recorder, "__init__", init)
    board_ = ph.Board(clock=Clock())
    assert board_.current()["state"] == "up"
    assert opened
    for key, paths in opened.items():
        listed = {one[1] for one in recorders[key].answers()
                  if one[0] in (kept_rows.FILE, kept_rows.DIR)}
        assert paths <= listed, paths - listed
    tally_log = str(log.round_log(kit / "tally"))
    for name in (NEEDING, ALSO):
        assert tally_log in {one[1] for one in board_.rows[name].answers}


def test_a_file_read_once_for_two_rows_makes_both_again(kit, made):
    board_ = ph.Board(clock=Clock())
    board_.current()
    made.clear()
    append(kit / "tally", "finish.done", stage="B1")
    _same(board_, Clock(), made)
    assert {NEEDING, ALSO, TALLY} <= set(made)


def test_a_design_written_where_none_was_gives_a_new_board_s(kit, made):
    board_ = ph.Board(clock=Clock())
    board_.current()
    made.clear()
    _design(kit, "ledger", page_kit.FRESH)
    _same(board_, Clock(), made)
    assert page_kit.FRESH in made


def _design(kit, slug: str, name: str) -> None:
    import design_kit

    page_kit.design(kit / slug, name, page_kit.stage("B1"))
    text = (kit / slug / "design.md").read_text(encoding="utf-8")
    (kit / slug / "design.md").write_text(design_kit.with_round_line(text),
                                          encoding="utf-8")


# -- the same board after each kind of change --------------------------------------------

def _module_says(monkeypatch, fresh, text: str) -> None:  # noqa: F811
    def show(module):
        fresh.append(module)
        return text

    monkeypatch.setattr(switches, "_show_module", show)


CHANGES = {
    "round's log": lambda kit, mp: page_kit.asking.ask(page_kit.FRESH, "Which?",
                                                       by="scout", origin="comms:1"),
    "project's log": lambda kit, mp: page_kit.asking.ask("kestrel", "Which repo?",
                                                         by="scout", origin="comms:1"),
    "design": lambda kit, mp: (kit / "needing" / "design.md").write_text(
        (kit / "needing" / "design.md").read_text(encoding="utf-8") + "\nMore.\n",
        encoding="utf-8"),
    "config": lambda kit, mp: page_kit.write_config(page_kit.CONFIG + "\n# changed\n"),
    "needed round's finish": lambda kit, mp: append(kit / "tally", "finish.done",
                                                    stage="B1"),
    "another round's close": lambda kit, mp: append(kit / "ledger", "round.closed"),
    "claim in another round": lambda kit, mp: append(
        kit / "tally", "build.claimed", stage="B1", build="00112233445566fe",
        role="builder", harness="claude", session="S1", act="A1"),
}


@pytest.mark.parametrize("change", sorted(CHANGES))
def test_the_board_after_a_change_is_a_new_board_s(kit, monkeypatch, change):
    clock = Clock()
    board_ = ph.Board(clock=clock)
    _same(board_, clock)
    CHANGES[change](kit, monkeypatch)
    _same(board_, clock)


def test_the_board_after_the_project_s_lead_or_place_changed_is_a_new_board_s(
        kit, monkeypatch):
    clock = Clock()
    board_ = ph.Board(clock=clock)
    _same(board_, clock)
    real_home, real_root = folders._home, folders._root

    def home(project, settings):
        found = real_home(project, settings)
        return folders.Home(found.project, found.rounds_dir, "lead-2")

    # The projects list is no file of the token's: a gather reads it at the git pass.
    monkeypatch.setattr(folders, "_home", home)
    clock.now_s += ph.GIT_PASS_S
    assert {one["lead"]["name"] for one in _same(board_, clock)["rounds"]
            if one["lead"]["from"] == "project"} == {"lead-2"}
    moved = Path.home() / "moved"
    moved.mkdir()
    monkeypatch.setattr(folders, "_root", lambda project: (
        (project, moved) if project == "osprey" else real_root(project)))
    clock.now_s += ph.GIT_PASS_S
    _same(board_, clock)


def test_git_and_the_settings_are_asked_again_on_a_git_pass(kit, monkeypatch, fresh,
                                                            made):  # noqa: F811
    clock = Clock()
    board_ = ph.Board(clock=clock)
    _same(board_, clock)
    made.clear()
    clock.now_s += ph.GIT_PASS_S
    _same(board_, clock, made)
    assert made == []
    root = folders.root("osprey")[1]
    page_kit.git(root, "switch", "-q", "branch-b1")
    page_kit.commit(root, "more")
    page_kit.git(root, "switch", "-q", "main")
    clock.now_s += ph.GIT_PASS_S
    _same(board_, clock, made)
    assert made == [SMALL]
    made.clear()
    for needs in ("lead", "operator"):
        _module_says(monkeypatch, fresh, json.dumps([
            {"name": "a.one", "value": needs == "lead", "declared": True}]))
        clock.now_s += ph.GIT_PASS_S
        _same(board_, clock, made)


def test_midnight_reaches_no_row(kit, monkeypatch, made):
    board_ = ph.Board(clock=Clock())
    first = board_.current()
    made.clear()
    real = log.stamp
    monkeypatch.setattr(log, "stamp", lambda when_s=None: real(
        when_s if when_s is not None else __import__("time").time() + 7 * 86400))
    board_.gathers = 0
    board_.git_at = -1e9
    second = board_.current()
    assert made == []
    assert [one for one in second["rounds"]] == [one for one in first["rounds"]]


# -- what is said of an open build from outside the logs ---------------------------------
# A queue project's round whose B1 has a worktree of its own, checked and verified at
# its tip; no reader here runs the trial merge, each reads what is kept.

@pytest.fixture
def built(ready, monkeypatch):
    """B1's worktree, `boards()`, which gives a new board, closed at the end, and the real
    trial merge, which nothing else runs."""
    tree = ready()
    real = trial.run
    monkeypatch.setattr(trial, "run", trial_kit._no_run)
    made_boards: list[ph.Board] = []

    def boards() -> ph.Board:
        made_boards.append(ph.Board(clock=Clock()))
        return made_boards[-1]

    yield tree, boards, real
    for one in made_boards:
        one.close()


def _same_closed(board_: ph.Board, clock: Clock, made: list | None = None) -> dict:
    """`board_`'s value, asserted equal to a new board's, that board closed; with its
    mark and the time it was read left out."""
    kept = board_.current()
    assert kept["state"] == "up", kept
    had = None if made is None else len(made)
    new = ph.Board(clock=Clock())
    try:
        assert _plain(kept) == _plain(new.current())
    finally:
        new.close()
    if made is not None:
        del made[had:]
    return _plain(kept)


def test_a_worktree_made_dirty_gives_a_new_board_s_at_the_git_pass(built, made):
    tree, boards, _real = built
    board_ = boards()
    clock = board_.clock
    before = _same_closed(board_, clock)
    (tree.root / trial_kit.STORY).write_text("not committed\n", encoding="utf-8")
    made.clear()
    clock.now_s += ph.GIT_PASS_S
    after = _same_closed(board_, clock, made)
    assert made == [trial_kit.ROUND]
    assert after != before


def test_a_commit_only_git_knows_of_changes_what_a_kept_build_is_doing(
        round_dir, built, made):  # noqa: F811
    """Claimed again after its report passed, a build waits for a check once a commit
    came after what was checked, which its log doesn't say; its line's times end in
    the same step."""
    tree, boards, _real = built
    [commissioned] = [one for one in log.read(log.round_log(round_dir))
                      if one["type"] == "build.commissioned"]
    append(round_dir, "build.claimed", stage="B1", build=commissioned["build"],
           role="builder", harness="claude", session="S1", act="A1")
    append(round_dir, "build.handed_in", stage="B1", state="done", block=True,
           tip=tree.rev())
    checking.check(trial_kit.ROUND, "B1", by="coder")
    board_ = boards()
    clock = board_.clock

    def step() -> str:
        value = _same_closed(board_, clock, made)
        [entry] = [one for one in value["doing"] if one["stage"] == "B1"]
        [round_] = [one for one in value["rounds"] if one["name"] == trial_kit.ROUND]
        lines = [one for one in round_["lines"] if one["stage"] == "B1"]
        assert lines and all(one["times"][-1] == {"part": entry["step"],
                                                  "from_at": entry["since_at"],
                                                  "to_at": None} for one in lines)
        return entry["step"]

    assert step() == stretches.MERGING
    before = log.round_log(round_dir).read_bytes()
    tree.commit("later.txt", "a commit after the check\n")
    made.clear()
    clock.now_s += ph.GIT_PASS_S
    assert step() == stretches.TO_CHECK
    assert made == [trial_kit.ROUND]
    assert log.round_log(round_dir).read_bytes() == before


def test_landings_give_a_new_board_s_and_leave_no_answers_behind(repo, built, made):
    """Each time main moves the row is made again, and the git answers kept about the
    head main left go."""
    _tree, boards, _real = built
    board_ = boards()
    clock = board_.clock
    _same_closed(board_, clock)
    kept = []
    for n in range(4):
        repo.commit(f"landed-{n}.txt")
        made.clear()
        clock.now_s += ph.GIT_PASS_S
        _same_closed(board_, clock, made)
        assert made == [trial_kit.ROUND]
        root, main = str(folders.root("proj-a")[1]), repo.rev("main")
        assert any(main in key for key in gitreads._MEMO)
        kept.append(sum(key[0] == root for key in list(gitreads._MEMO)))
    assert kept[1:] == kept[1:2] * 3


def test_a_trial_answer_kept_gives_a_new_board_s(repo, built, made):
    tree, boards, real = built
    repo.commit(trial_kit.STORY, trial_kit.story(last="six, main's"))
    tip, target = tree.rev(), repo.rev("main")
    answer = real(repo.root, tip, target)
    board_ = boards()
    clock = board_.clock
    before = _same_closed(board_, clock)
    made.clear()
    # The kept answers are said of the build as git is: read again at the git pass.
    trial.keep("proj-a", tip, target, answer)
    clock.now_s += ph.GIT_PASS_S
    after = _same_closed(board_, clock, made)
    assert made == [trial_kit.ROUND]
    assert after != before


def test_a_queue_line_gives_a_new_board_s(repo, round_dir, built):
    tree, boards, _real = built
    # A session's claim, so the build's step shows in that session's work.
    [commissioned] = [one for one in log.read(log.round_log(round_dir))
                      if one["type"] == "build.commissioned"]
    append(round_dir, "build.claimed", stage="B1", build=commissioned["build"],
           role="builder", harness="claude", session="S1", act="A1")
    board_ = boards()
    clock = board_.clock
    before = _same_closed(board_, clock)
    path = queue_file.queue_file("proj-a")
    path.parent.mkdir(parents=True, exist_ok=True)
    joined = {"event": queue_file.JOIN, "at": log.stamp(), "round": trial_kit.ROUND,
              "stage": "B1", "tip": tree.rev(), "main": repo.rev("main"),
              "urgent": False, "by": "coder"}
    with path.open("ab") as fh:
        fh.write((json.dumps(joined) + "\n").encode("utf-8"))
    after = _same_closed(board_, clock)
    assert {key: one for key, one in after.items() if key != "work"} == {
        key: one for key, one in before.items() if key != "work"}
    assert [one["text"] for one in after["work"]] == [f"a-round B1 · {build_count.WAITING}"]
    assert after["work"] != before["work"]


# -- what is made and what is kept -------------------------------------------------------

def test_one_changed_log_makes_one_row(kit, made):
    board_ = ph.Board(clock=Clock())
    board_.current()
    made.clear()
    page_kit.asking.ask(page_kit.FRESH, "Which?", by="scout", origin="comms:1")
    board_.current()
    assert made == [page_kit.FRESH]


def test_a_row_made_again_reads_no_round_it_needs_or_cites(kit, made, monkeypatch):
    """What the rows' needs and citations read of other rounds stays from the last
    gather, for the logs a row names and no others."""
    clock = Clock()
    board_ = ph.Board(clock=clock)
    board_.current()
    reads: list[str] = []
    real = log.read_round
    monkeypatch.setattr(log, "read_round",
                        lambda path: reads.append(Path(path).parent.name) or real(path))
    made.clear()
    page_kit.asking.ask(NEEDING, "Which?", by="scout", origin="comms:1")
    reads.clear()
    board_.current()
    assert made == [NEEDING]
    assert reads == [NEEDING.partition("/")[2]]
    named = {key for row in board_.rows.values() for kind, key, _value in row.answers
             if kind == kept_rows.FILE}
    assert board_.closed  # rounds read for the strip, which no row names
    for table in (board_.cited.needed, board_.cited.cited):
        assert log.round_log(kit / "tally") in table
        assert {str(path) for path in table} <= named
    _same(board_, clock)


def test_no_fold_of_a_log_is_alive_after_a_gather(kit, monkeypatch):
    folds: list[weakref.ref] = []
    real = states.fold

    def fold(*args, **kwargs):
        found = real(*args, **kwargs)
        folds.append(weakref.ref(found))
        return found

    monkeypatch.setattr(states, "fold", fold)
    board_ = ph.Board(clock=Clock())
    board_.current()
    gc.collect()
    assert folds
    assert [one for one in folds if one() is not None] == []


def test_a_gather_lets_go_of_each_round_s_fold_once_its_row_is_made(kit, monkeypatch):
    """When every row is made, no open round's fold is alive any more, a cited one's
    neither, and its citations read its log no second time."""
    folds: list[tuple[str, weakref.ref]] = []
    reads: list[str] = []
    alive: list[str] = []
    real_fold, real_read, real_strip = states.fold, log.read_round, ph.Board._strip_closed

    def read(path):
        reads.append(Path(path).parent.name)
        return real_read(path)

    def fold(events):
        events = list(events)
        found = real_fold(events)
        if events and events[0]["type"] == log.OPENED:
            folds.append((events[0]["at"], weakref.ref(found)))
        return found

    def strip(self, *args, **kwargs):
        gc.collect()
        alive.extend(at for at, one in folds if one() is not None)
        return real_strip(self, *args, **kwargs)

    monkeypatch.setattr(states, "fold", fold)
    monkeypatch.setattr(log, "read_round", read)
    monkeypatch.setattr(ph.Board, "_strip_closed", strip)
    value = ph.Board(clock=Clock()).current()
    assert len(value["rounds"]) > 3 and len(folds) >= len(value["rounds"])
    assert alive == []
    slugs = [one["slug"] for one in value["rounds"]]
    assert sorted(name for name in reads if name in slugs) == sorted(slugs)


def test_the_records_keep_eight_rounds_closed_ones_too_each_for_a_minute(kit, monkeypatch):
    clock = Clock()
    board_ = ph.Board(clock=clock)
    value = board_.current()
    names = [one["name"] for one in value["rounds"]][:6] + [
        one["name"] for one in value["closed"]][:4]
    assert len(names) == 10
    folds: list[weakref.ref] = []
    made: list[str] = []
    real_fold, real_part = states.fold, board.part

    def fold(*args, **kwargs):
        found = real_fold(*args, **kwargs)
        folds.append(weakref.ref(found))
        return found

    def part(found, *args, **kwargs):
        made.append(found.name)
        return real_part(found, *args, **kwargs)

    monkeypatch.setattr(states, "fold", fold)
    monkeypatch.setattr(board, "part", part)
    for name in names:
        assert board_.record(board.CARD, name) is not None, name
    assert made == names
    assert len(board_.records) == ph.RECORDS_MAX
    # A second look at any of the last eight costs nothing.
    made.clear()
    for name in names[-ph.RECORDS_MAX:]:
        assert board_.record(board.CARD, name) is not None
    assert made == []
    clock.now_s += ph.RECORDS_FOR_S - 1
    board_.record(board.CARD, names[-1])
    clock.now_s += 1
    board_.due()
    assert len(board_.records) == 1
    clock.now_s += ph.RECORDS_FOR_S
    board_.due()
    assert len(board_.records) == 0
    gc.collect()
    assert folds
    assert [one for one in folds if one() is not None] == []


# -- the name read -----------------------------------------------------------------------

LEAD = "every-lead@kestrel"
LONG_AGO = "2000-01-01T00:00:00Z"


def _today_named(name, span, parts, waiting) -> dict:
    """The name read as a walk over each round's part gave it, kept here."""
    rounds, found_events, led = [], [], set()
    for part_ in parts:
        state = part_.state
        lead = part_.lead
        leads_it = lead is not None and lead.get("name") == name
        stages = []
        for act in board.acts(part_):
            build = act["build"]
            commission = checking.commission_of(state, build)
            builder = step_workers.build_worker(state, build).builder
            if builder != name or not span.started_by_end(commission.get("at")):
                continue
            if build.ended is None or span.after_start(act["event"].get("at")):
                if build.stage not in stages:
                    stages.append(build.stage)
        if not leads_it and not stages:
            continue
        if leads_it:
            led.add(part_.name)
        ended = state.ended
        rounds.append({"round": part_.name, "project": part_.found.project,
                       "leads": leads_it, "stages": stages, "step": board.step_of(part_),
                       "ended": None if ended is None else {"how": ended.how,
                                                            "at": ended.at}})
        for event in state.history:
            step, stage = board.event_step(event)
            if span.holds(event.get("at")) and (
                    leads_it or stage in stages or event.get("stage") in stages):
                found_events.append({
                    "round": part_.name,
                    "stage": stage if stage is not None else event.get("stage"),
                    "step": step, "n": event.get("n"), "at": event.get("at"),
                    "words": board.act_words(event)})
    found_events.sort(key=lambda one: (by_name.when(one["at"]), one["round"], one["n"] or 0))
    older = max(0, len(found_events) - by_name.EVENTS_MAX)
    asked = [dict(one) for one in waiting.get("questions", ())
             if span.holds(one.get("at"))
             and (one.get("by") == name or one.get("holder") in led)]
    asked.sort(key=lambda one: (by_name.when(one["at"]), one.get("holder") or "",
                                one.get("id") or ""))
    rounds.sort(key=lambda one: one["round"])
    return {"rounds": rounds, "events": found_events[older:], "older": older,
            "questions": asked}


def test_the_name_read_makes_no_part_and_reads_no_open_round_s_log(kit, monkeypatch):
    opening.open_round("kestrel/shelf", description="a shelf", by="planner", lead=LEAD)
    append(kit / "shelf", "round.closed")
    board_ = ph.Board(clock=Clock())
    monkeypatch.setattr(ph, "BOARD", board_)
    for one in board_.current()["rounds"]:
        leads.mark(one["name"], LEAD, by="planner")
    value = board_.current()
    held = board_.held
    open_names = [one["name"] for one in value["rounds"]]
    span = by_name.Span(by_name.when(LONG_AGO), None)
    parts = [ph._part_of(held, name, held.rows[name]) for name in open_names]
    parts += [ph._log_part(one["name"], held.settings) for one in value["closed"]
              if span.after_start(one["ended_at"])]
    today = ph.cut(_today_named(LEAD, span, [one for one in parts if one is not None],
                                held.waiting))
    made: list[str] = []
    opened: list[str] = []
    watching = threading.Event()
    real_part = board.part

    def part(found, *args, **kwargs):
        made.append(found.name)
        return real_part(found, *args, **kwargs)

    def hook(event, args):
        if watching.is_set() and event == "open" and args \
                and isinstance(args[0], (str, os.PathLike)):
            opened.append(os.path.abspath(os.fspath(args[0])))

    sys.addaudithook(hook)
    monkeypatch.setattr(board, "part", part)
    open_logs = {str(log.round_log(held.round_dirs[name])) for name in open_names}
    watching.set()
    try:
        got = ph._named({}, LEAD, span, value)
    finally:
        watching.clear()
    assert [name for name in made if name in open_names] == []
    assert open_logs and not open_logs & set(opened)
    assert got == today
    assert {one["round"] for one in got["rounds"]} >= {*open_names, "kestrel/shelf"}
    # A closed round's facts are read once and kept under its log's stat.
    made.clear()
    assert ph._named({}, LEAD, span, value) == got
    assert made == []


# -- the first rows ----------------------------------------------------------------------

def _so_far(board_: ph.Board, size: int) -> dict:
    """The board route's answer once its first rows hold `size` rows."""
    for _ in range(400):
        answer = asyncio.run(board_.answer())
        so_far = answer.get("so_far")
        if so_far is not None and len(so_far["rounds"]) == size:
            return answer
        time.sleep(0.05)
    raise AssertionError(f"the first rows never held {size}: {answer}")


def test_each_asker_gets_the_first_rows_as_soon_as_there_are_some(kit, monkeypatch):
    """While no board is whole, an ask is answered once a row is made and not at the end
    of its wait: askers that came before any row, and one that comes after; none sooner
    than the least wait, so a page that asks again at once is slowed."""
    monkeypatch.setattr(ph, "ANSWER_WITHIN_S", 30.0)
    monkeypatch.setattr(ph, "FIRST_ROWS_AFTER_S", 0.3, raising=False)
    rows_go, builds_go = threading.Event(), threading.Event()
    real_make, real_read = ph._make, open_builds.read

    def make(name, *args, **kwargs):
        rows_go.wait(20)
        return real_make(name, *args, **kwargs)

    def read(*args, **kwargs):
        builds_go.wait(20)
        return real_read(*args, **kwargs)

    monkeypatch.setattr(ph, "_make", make)
    monkeypatch.setattr(open_builds, "read", read)
    board_ = ph.Board(clock=Clock())

    async def run():
        asked = [asyncio.ensure_future(board_.answer()) for _ in range(3)]
        await asyncio.sleep(0.6)
        early = [one.done() for one in asked]
        rows_go.set()
        first = await asyncio.wait_for(asyncio.gather(*asked), 10)
        begun = time.monotonic()
        later = await asyncio.wait_for(board_.answer(), 10)
        return early, first, later, time.monotonic() - begun

    try:
        early, first, later, took = asyncio.run(run())
        assert board_.value is None
    finally:
        rows_go.set()
        builds_go.set()
    assert early == [False] * 3
    for answer in (*first, later):
        assert answer["reading"] is not None and "rounds" not in answer
        assert answer["so_far"]["rounds"]
    assert took >= 0.29
    assert board_.row_waiters == []
    board_.current()


def test_a_board_whole_within_the_least_wait_is_given_whole(kit, monkeypatch):
    monkeypatch.setattr(ph, "ANSWER_WITHIN_S", 60.0)
    monkeypatch.setattr(ph, "FIRST_ROWS_AFTER_S", 60.0)
    answer = asyncio.run(ph.Board(clock=Clock()).answer())
    assert answer["reading"] is None and answer["rounds"] and "so_far" not in answer


def test_the_first_gather_gives_rows_while_a_slow_round_is_held_the_operator_s_first(
        kit, monkeypatch):
    opening.open_round("kestrel/one-more", description="one more round", by="planner")
    with_builds = {one.round for one in open_builds.read().builds}
    before = ph.Board(clock=Clock()).current()
    names = [one["name"] for one in before["rounds"]]
    plain = [name for name in names if name not in with_builds]
    # Three more of the operator's rounds with no open build, one with two questions.
    free = [name for name in plain if not board.items_of(before["waiting"], name).count]
    for name, words in ((free[0], "Which?"), (free[0], "And which?"),
                        (free[1], "Where?"), (free[2], "When?")):
        page_kit.asking.ask(name, words, by="scout", origin="comms:1")
    whole = ph.Board(clock=Clock()).current()
    count = {name: board.items_of(whole["waiting"], name).count for name in names}
    mine = [name for name in plain if count[name]]
    assert len(mine) >= 3 and len(plain) > len(mine) and with_builds & set(names)
    # The operator's round with no open build first in line is held, and so is the read
    # of the open builds: the other thread makes every other row of a round without one.
    slow = max(plain, key=lambda name: count[name])
    monkeypatch.setattr(at_once, "AT_MOST", 2)
    monkeypatch.setattr(ph, "ANSWER_WITHIN_S", 0.2)
    started, go, builds_go = threading.Event(), threading.Event(), threading.Event()
    lock = threading.Lock()
    order: list[str] = []
    real_make, real_read = ph._make, open_builds.read

    def make(name, *args, **kwargs):
        with lock:
            order.append(name)
        if name == slow:
            started.set()
            go.wait(10)
        return real_make(name, *args, **kwargs)

    def read(*args, **kwargs):
        builds_go.wait(10)
        return real_read(*args, **kwargs)

    monkeypatch.setattr(ph, "_make", make)
    monkeypatch.setattr(open_builds, "read", read)
    board_ = ph.Board(clock=Clock())
    gather = threading.Thread(target=board_.current, daemon=True)
    gather.start()
    try:
        assert started.wait(10)
        answer = _so_far(board_, len(plain) - 1)
        so_far = answer["so_far"]
        # No board yet: the count and the rows read so far, the held one not among them.
        assert "rounds" not in answer and answer["reading"]["of"] == len(names)
        assert {one["name"] for one in so_far["rounds"]} == set(plain) - {slow}
        for key in ("waiting", "counted", "closed", "notices"):
            assert so_far[key] == whole[key], key
        # The operator's rounds were taken first, most items first; the two threads
        # start the first two together.
        assert set(order[:len(mine)]) == set(mine) and slow in order[:2]
        taken = [count[name] for name in order[2:len(mine)]]
        assert taken == sorted(taken, reverse=True)
        # Once the open builds are read, a round with one gets its row.
        builds_go.set()
        answer = _so_far(board_, len(names) - 1)
        assert {one["name"] for one in answer["so_far"]["rounds"]} == set(names) - {slow}
    finally:
        builds_go.set()
        go.set()
        gather.join(20)
    # The finished board is in the listing's order, as a new board's, and has no so_far.
    final = board_.current()
    assert "so_far" not in final
    assert _plain(final) == _plain(whole)
