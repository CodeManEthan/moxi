"""The page's gather: one reading of the open builds a gather, each round's part kept
while nothing it was made from changed, the git pass, the lock a route and the poller
share, the records, the strip's closed rounds, and that nothing is written."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import threading
import time
from datetime import timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import design_kit
import pytest
from conftest import GitRepo

from moxi_rounds import (asking, board, checking, ci_times, freezing, gitreads, listing, log,
                         next_step, open_builds, opening, paths, showing, steps, verdicts)
from moxi_rounds.errors import RoundsError, UnfencedTest

ph = pytest.importorskip("moxi_rounds.pagehandlers")

BUSY = "kestrel/billing-export"
QUIET = "kestrel/ledger"
OTHER = "kestrel/archive"
BASE = "0" * 40


class Clock:
    def __init__(self):
        self.now_s = 1000.0

    def __call__(self) -> float:
        return self.now_s


@pytest.fixture
def kit(tmp_path, add_project, write_config, capsys):
    """Three rounds of `kestrel`: `billing-export`, verified with stage B1 commissioned
    (an open build); `ledger`, fresh; and `archive`, fresh. Returns the rounds folder."""
    add_project("kestrel", notes_root=tmp_path / "notes")
    write_config("")
    for name in (BUSY, QUIET, OTHER):
        opening.open_round(name, description="a placeholder round", by="planner")
    rounds_dir = tmp_path / "notes" / "rounds"
    verified(rounds_dir, BUSY)
    commission(rounds_dir / "billing-export")
    capsys.readouterr()
    return rounds_dir


def verified(rounds_dir, name: str) -> None:
    """Freeze a design of one stage, B1, for the round `name`, verified publishable."""
    round_dir = rounds_dir / name.partition("/")[2]
    (round_dir / "design.md").write_text(design_kit.with_rows(design_kit.with_round_line(
        "# A design\n\n```toml rounds\n[[stage]]\nid = \"B1\"\nrepo = \"kestrel\"\n"
        "branch = \"branch-b1\"\ndone_when = \"tests\"\nafter = []\n```\n")), encoding="utf-8")
    freezing.freeze(name, by="lead")
    report = round_dir / "report-1.md"
    report.write_text('# Report\n\n```toml rounds\nverdict = "publishable"\npass = "full"\n'
                      'by = "checker"\nmodel = "m"\nkind = "design"\ndesign = 1\n'
                      'exists = "searched"\n```\n',
                      encoding="utf-8")
    verdicts.record(name, report, by="checker")


def append(round_dir, event_type: str, *, at: str | None = None, **fields) -> None:
    log.append(log.round_log(round_dir), event_type, fields, by="lead", at=at)


def ask(target: str, text: str = "Which ledger keeps the totals?") -> None:
    asking.ask(target, text, by="scout", origin="comms:1")


def commission(round_dir, stage_id: str = "B1", *, at: str | None = None) -> None:
    append(round_dir, "build.commissioned", at=at, stage=stage_id, repo="kestrel",
           branch=f"branch-{stage_id.lower()}", base=BASE, target="main",
           builder="builder-1", build="0123456789abcdef")


@pytest.fixture
def made(monkeypatch):
    """The names of the rounds whose part a gather made, in order."""
    names: list[str] = []
    real = ph._make

    def make(name, *args, **kwargs):
        names.append(name)
        return real(name, *args, **kwargs)

    monkeypatch.setattr(ph, "_make", make)
    return names


def remade(board_: ph.Board, made: list[str], change) -> set[str]:
    """The rounds whose part is made again by the gather after `change`."""
    board_.current()
    made.clear()
    change()
    board_.current()
    return set(made)


# -- one reading a gather ----------------------------------------------------------------

def test_a_gather_reads_the_open_builds_once(kit, monkeypatch):
    calls = []
    real = open_builds.read
    monkeypatch.setattr(open_builds, "read",
                        lambda *args, **kwargs: calls.append(1) or real(*args, **kwargs))
    value = ph.Board(clock=Clock()).current()
    assert value["state"] == "up"
    assert calls == [1]


def test_steps_are_read_once_for_each_part_made(kit, monkeypatch, made):
    calls, depth = [], [0]
    real = steps.of

    def of(*args, **kwargs):
        # A step's own rule may read the steps again (the retro reads whether the
        # rest are done): only the reads the gather makes are counted.
        if not depth[0]:
            calls.append(1)
        depth[0] += 1
        try:
            return real(*args, **kwargs)
        finally:
            depth[0] -= 1

    monkeypatch.setattr(steps, "of", of)
    board_ = ph.Board(clock=Clock())
    board_.current()
    assert len(calls) == len(made) == 3
    ask(QUIET)
    made.clear()
    calls.clear()
    board_.current()
    assert len(calls) == 1 and made == [QUIET]


def test_a_token_that_did_not_change_gathers_nothing(kit, made):
    board_ = ph.Board(clock=Clock())
    first = board_.current()
    assert board_.current() is first
    assert board_.gathers == 1
    assert len(made) == 3


# -- what a part is kept under -----------------------------------------------------------

def test_a_part_is_made_again_when_its_own_log_is_written(kit, made):
    board_ = ph.Board(clock=Clock())
    assert remade(board_, made, lambda: ask(QUIET)) == {QUIET}


def test_a_part_is_made_again_when_its_project_s_log_is_written(kit, made):
    board_ = ph.Board(clock=Clock())

    assert remade(board_, made, lambda: ask("kestrel")) == {BUSY, QUIET, OTHER}


def test_a_part_is_made_again_when_its_design_is_edited(kit, made):
    board_ = ph.Board(clock=Clock())
    change = lambda: (kit / "billing-export" / "design.md").write_text(  # noqa: E731
        "# changed\n", encoding="utf-8")
    assert remade(board_, made, change) == {BUSY}


def test_every_part_is_made_again_when_the_config_changes(kit, made, write_config):
    board_ = ph.Board(clock=Clock())
    assert remade(board_, made, lambda: write_config("[models]\n")) == {BUSY, QUIET, OTHER}


def test_a_round_s_close_makes_again_only_the_rows_that_asked(kit, made):
    board_ = ph.Board(clock=Clock())
    assert remade(board_, made, lambda: append(kit / "archive", "round.closed")) == {
        OTHER}
    assert set(board_.rows) == {BUSY, QUIET} and set(board_.closed) == {OTHER}


def test_a_git_pass_in_which_git_says_the_same_makes_no_row(kit, made):
    clock = Clock()
    board_ = ph.Board(clock=clock)
    board_.current()
    made.clear()
    clock.now_s += ph.GIT_PASS_S - 1
    board_.current()
    assert made == []
    clock.now_s += 1
    board_.current()
    # Git says what it said, so no row is made again.
    assert made == []
    assert board_.gathers == 2


def test_a_build_s_git_state_is_the_current_reading_s(kit, made, monkeypatch):
    said = ["first reading"]
    real = open_builds.read

    def read(*args, **kwargs):
        found = real(*args, **kwargs)
        return open_builds.OpenBuilds(
            found.computed, found.repo,
            tuple(open_builds.OpenBuild(one.round, one.build,
                                        problem=RoundsError(said[0]))
                  for one in found.builds))

    monkeypatch.setattr(open_builds, "read", read)
    board_ = ph.Board(clock=Clock())
    board_.current()
    said[0] = "second reading"
    made.clear()
    (kit / "ledger" / "design.md").write_text("# ledger\n", encoding="utf-8")
    board_.current()
    # What was said of its open build changed, so its row is made again.
    assert BUSY in made
    facts = {one["key"]: one["value"]
             for one in board_.record("step", BUSY, column="build", stage="B1")["facts"]}
    assert facts["problem"] == "second reading"


# -- the lock a route and the poller share -----------------------------------------------

def _held(monkeypatch):
    """The open builds' read held until `go` is set; `started` is set once it began."""
    started, go = threading.Event(), threading.Event()
    real = open_builds.read

    def read(*args, **kwargs):
        started.set()
        go.wait(10)
        return real(*args, **kwargs)

    monkeypatch.setattr(open_builds, "read", read)
    return started, go


def test_a_route_read_during_the_poller_s_gather_answers_that_gather_s_value(
        kit, monkeypatch):
    board_ = ph.Board(clock=Clock())
    started, go = _held(monkeypatch)
    got = {}
    poller = threading.Thread(target=lambda: got.setdefault("poller", board_.current()))
    poller.start()
    assert started.wait(10)
    route = threading.Thread(target=lambda: got.setdefault("route", board_.current()))
    route.start()
    go.set()
    poller.join(10)
    route.join(10)
    assert got["route"] is got["poller"]
    assert board_.gathers == 1


def test_the_poller_asks_nothing_while_a_gather_runs(kit, monkeypatch):
    board_ = ph.Board(clock=Clock())
    started, go = _held(monkeypatch)
    route = threading.Thread(target=board_.current)
    route.start()
    assert started.wait(10)
    assert board_.due() is False
    go.set()
    route.join(10)


def _published(board_) -> list[dict]:
    """The topic values `board_` publishes from now on."""
    published: list[dict] = []
    board_.publish = published.append
    return published


def test_a_poller_tick_after_a_route_s_gather_gathers_nothing(kit):
    board_ = ph.Board(clock=Clock())
    board_.current()

    async def run():
        feed = ph._Feed(asyncio.get_running_loop(), board_)
        feed.task.cancel()
        await feed.tick()
        await feed.tick()
        return feed

    feed = asyncio.run(run())
    assert board_.gathers == 1
    assert feed.topics._latest([ph.TOPIC]) == [(ph.TOPIC, board_.topic)]


def test_the_topic_carries_the_mark_and_moves_n_only_for_a_board_that_differs(
        kit, monkeypatch):
    stamp = ["2026-01-01T00:00:00Z"]
    monkeypatch.setattr(log, "stamp", lambda when_s=None: stamp[0])
    board_ = ph.Board(clock=Clock())
    published = _published(board_)
    first = board_.current()
    stamp[0] = "2026-01-01T00:00:01Z"
    board_.git_at = None
    second = board_.current()
    assert second["read_at"] != first["read_at"]
    assert second["mark"] == first["mark"] == f"{board_.start}.1"
    ask(QUIET)
    third = board_.current()
    assert third["mark"] == f"{board_.start}.2"
    told = [one for one in published if one["reading"] is None]
    assert told == [{"mark": one["mark"], "read_at": one["read_at"], "reading": None}
                    for one in (first, second, third)]
    assert all(len(json.dumps(one)) < 1024 for one in published)
    # Another board's marks never meet this one's, at any count.
    assert ph.Board().start != board_.start


def test_the_first_reading_is_counted_and_told_at_most_every_two_seconds(kit):
    clock = Clock()
    board_ = ph.Board(clock=clock)
    published = _published(board_)
    board_.current()
    reading = [one for one in published if one["reading"] is not None]
    # Told as it starts, before any round is read; the rounds read in under 2 s add none.
    assert reading == [{"mark": f"{board_.start}.0", "read_at": None,
                        "reading": {"done": 0, "of": 3}}]
    board_.reading, published[:] = {"done": 1, "of": 3}, []
    # Over 4.5 s, told at 2 s and at 4 s.
    for _ in range(9):
        clock.now_s += 0.5
        board_._told_reading()
    assert len(published) == 2


def test_a_round_counts_as_read_once_its_part_is_made_or_failed(kit, monkeypatch):
    monkeypatch.setattr(ph, "READING_EVERY_S", 0.0)
    board_ = ph.Board(clock=Clock())
    published = _published(board_)
    real, held, all_held, go = ph._make, [], threading.Event(), threading.Event()

    def make(name, *args, **kwargs):
        held.append(name)
        if len(held) == 3:
            all_held.set()
        go.wait(10)
        if name == held[0]:
            raise ValueError("this round's part can't be made")
        return real(name, *args, **kwargs)

    monkeypatch.setattr(ph, "_make", make)
    asker = threading.Thread(target=board_.current, daemon=True)
    asker.start()
    assert all_held.wait(10)
    # Every part is being made and none is done: nothing counts as read yet.
    assert board_.reading == {"done": 0, "of": 3}
    go.set()
    asker.join(10)
    told = [one["reading"]["done"] for one in published if one["reading"] is not None]
    assert told == [0, 1, 2, 3]


def test_a_held_first_gather_answers_how_far_it_is_and_then_the_board_behind(
        kit, monkeypatch):
    monkeypatch.setattr(ph, "ANSWER_WITHIN_S", 0.2)
    monkeypatch.setattr(log, "stamp", lambda when_s=None: "2026-01-01T00:00:00Z")
    board_ = ph.Board(clock=Clock())
    started, go = _held(monkeypatch)
    waiting = asyncio.run(board_.answer())
    assert started.is_set()
    so_far, reading = waiting.pop("so_far"), waiting.pop("reading")
    assert waiting == {"mark": f"{board_.start}.0", "behind": False}
    # The rounds with no open build are read beside the held read of the open builds.
    assert reading["of"] == 3 and reading["done"] < 3
    # What every row shares is read before any row, and the rows made so far are there.
    assert set(so_far) == {"today", "waiting", "counted", "closed", "notices", "columns",
                           "rounds"}
    go.set()
    held = {one.round for one in open_builds.read().builds}
    assert held and not {one["name"] for one in so_far["rounds"]} & held
    first = board_.current()
    assert so_far["waiting"] == first["waiting"] and so_far["counted"] == first["counted"]
    assert so_far["closed"] == first["closed"] and so_far["notices"] == first["notices"]
    # Ten minutes on, a change and a held gather: the board read then, marked behind.
    go.clear()
    started.clear()
    ask(QUIET)
    behind = asyncio.run(board_.answer())
    assert started.is_set()
    assert behind["behind"] is True and behind["reading"] is None
    assert (behind["read_at"], behind["mark"]) == (first["read_at"], first["mark"])
    assert behind["rounds"] == first["rounds"]
    go.set()


def test_a_token_that_is_slow_to_take_is_answered_in_time_and_starts_its_gather(
        kit, monkeypatch):
    monkeypatch.setattr(ph, "ANSWER_WITHIN_S", 0.2)
    board_ = ph.Board(clock=Clock())
    go = threading.Event()
    real = ph.take_token

    def take(memo):
        go.wait(10)
        return real(memo)

    monkeypatch.setattr(ph, "take_token", take)

    async def asked():
        """An answer given while the token is held, and whether it was, then the gather
        that token starts, with no other asker."""
        go.clear()
        before = board_.gathers
        answer = await board_.answer()
        early = not go.is_set() and board_.gathers == before
        go.set()
        for _ in range(1000):
            if board_.gathers > before and board_.run is None:
                break
            await asyncio.sleep(0.01)
        return answer, early, board_.gathers - before

    first, early, gathers = asyncio.run(asked())
    assert first == {"mark": f"{board_.start}.0", "behind": False,
                     "reading": {"done": 0, "of": 0}}
    assert early and gathers == 1
    ask(QUIET)
    second, early, gathers = asyncio.run(asked())
    assert second["behind"] is True and second["mark"] == f"{board_.start}.1"
    assert early and gathers == 1
    assert board_.value["mark"] == f"{board_.start}.2"


def test_the_token_s_time_comes_off_the_wait_for_the_gather(kit, monkeypatch):
    monkeypatch.setattr(ph, "ANSWER_WITHIN_S", 1.5)
    board_ = ph.Board(clock=Clock())
    _started, go = _held(monkeypatch)
    real = board_._wanted

    def wanted():
        time.sleep(1.2)
        return real()

    monkeypatch.setattr(board_, "_wanted", wanted)

    async def run():
        began = time.monotonic()
        answer = await board_.answer()
        return answer, time.monotonic() - began

    answer, took = asyncio.run(run())
    run_ = board_.run
    go.set()
    assert run_ is None or run_.done.wait(10)
    assert "rounds" not in answer
    assert took < 2.6  # the whole wait after the token would make it 2.7 or more


@pytest.mark.parametrize("why", ["a change", "the git pass"])
def test_an_asker_while_the_new_board_is_marked_never_gets_the_old_one_as_present(
        kit, monkeypatch, why):
    monkeypatch.setattr(ph, "ANSWER_WITHIN_S", 0.2)
    clock = Clock()
    board_ = ph.Board(clock=clock)
    first = board_.current()
    marking, go = threading.Event(), threading.Event()
    real = board_._marked

    def marked(value):
        marking.set()
        go.wait(10)
        return real(value)

    monkeypatch.setattr(board_, "_marked", marked)
    if why == "a change":
        ask(QUIET)
    else:
        clock.now_s += ph.GIT_PASS_S
    gather = threading.Thread(target=board_.current)
    gather.start()
    assert marking.wait(10)
    during = asyncio.run(board_.answer())
    go.set()
    gather.join(10)
    assert during["mark"] == first["mark"] and during["behind"] is True
    after = asyncio.run(board_.answer())
    assert after["behind"] is False
    if why == "a change":
        assert after["mark"] == f"{board_.start}.2"


def test_a_change_made_while_a_gather_runs_is_in_the_first_answer_not_behind(
        kit, monkeypatch):
    monkeypatch.setattr(ph, "ANSWER_WITHIN_S", 30.0)
    monkeypatch.setattr(ph, "FIRST_ROWS_AFTER_S", 30.0)
    board_ = ph.Board(clock=Clock())
    board_.current()
    ask(OTHER)
    started, go = _held(monkeypatch)
    poller = threading.Thread(target=board_.current)
    poller.start()
    assert started.wait(10)
    ask(QUIET, "Which ledger keeps the change made during the gather?")
    threading.Timer(0.3, go.set).start()
    answer = asyncio.run(board_.answer())
    poller.join(10)
    assert answer["behind"] is False
    texts = [one["text"] for one in answer["waiting"]["questions"]]
    assert "Which ledger keeps the change made during the gather?" in texts
    assert board_.gathers == 3


def test_files_that_change_during_every_gather_give_each_finished_board(
        kit, monkeypatch):
    monkeypatch.setattr(ph, "ANSWER_WITHIN_S", 0.5)
    board_ = ph.Board(clock=Clock())
    board_.current()
    real = open_builds.read
    asked = []

    def read(*args, **kwargs):
        asked.append(1)
        ask(QUIET, f"Which ledger keeps the line written in gather {len(asked)}?")
        return real(*args, **kwargs)

    monkeypatch.setattr(open_builds, "read", read)
    ask(OTHER)
    for _ in range(4):
        finished = board_.n
        answer = asyncio.run(board_.answer())
        # Never the count: the newest board finished before it was asked, or a newer one.
        assert "rounds" in answer
        assert int(answer["mark"].rpartition(".")[2]) >= finished
        if board_.run is not None:
            board_.run.done.wait(10)
    assert board_.n >= 4


def test_requests_past_the_waiting_cap_are_answered_at_once(kit, monkeypatch):
    monkeypatch.setattr(ph, "ANSWER_WITHIN_S", 30.0)
    monkeypatch.setattr(ph, "FIRST_ROWS_AFTER_S", 30.0)
    board_ = ph.Board(clock=Clock())
    monkeypatch.setattr(ph, "BOARD", board_)
    started, go = _held(monkeypatch)
    timer = threading.Timer(2.0, go.set)
    timer.start()

    async def run():
        tasks = [asyncio.ensure_future(board_.answer()) for _ in range(20)]
        await asyncio.sleep(0.5)
        early = [task.result() for task in tasks if task.done()]
        waiting = board_.waiting
        took = time.monotonic()
        record = ph.record(SimpleNamespace(query={"what": "card", "round": QUIET}))
        took = time.monotonic() - took
        await asyncio.gather(*tasks)
        return early, waiting, record, took, [task.result() for task in tasks]

    early, waiting, record, took, answers = asyncio.run(run())
    timer.cancel()
    assert started.is_set()
    assert len(early) == 4 and waiting == ph.WAITING_MAX == 16
    assert all(one["reading"] is not None and "rounds" not in one for one in early)
    assert record == {"gone": False, "reading": True, "record": None} and took < 1
    assert sum(1 for one in answers if "rounds" in one) == 16


def test_a_gather_that_raises_gives_each_waiting_asker_error_and_the_next_gathers(
        kit, monkeypatch):
    board_ = ph.Board(clock=Clock())
    started, go = _held(monkeypatch)
    real = board_._gather
    calls = []

    def gather(token, *, git_pass):
        calls.append(1)
        if len(calls) == 1:
            started.wait(10)
            raise RuntimeError("the gather broke")
        return real(token, git_pass=git_pass)

    monkeypatch.setattr(board_, "_gather", gather)
    monkeypatch.setattr(ph, "ANSWER_WITHIN_S", 30.0)
    monkeypatch.setattr(ph, "FIRST_ROWS_AFTER_S", 30.0)

    async def run():
        tasks = [asyncio.ensure_future(board_.answer()) for _ in range(2)]
        for _ in range(500):
            if board_.waiting == 2:
                break
            await asyncio.sleep(0.01)
        started.set()
        return await asyncio.gather(*tasks)

    go.set()
    got = asyncio.run(run())
    assert [one["state"] for one in got] == ["error", "error"]
    assert "the gather broke" in got[0]["detail"]
    assert board_.current()["state"] == "up"
    assert len(calls) == 2


# -- a test's fence refusal during a gather ----------------------------------------------

def _refusal() -> UnfencedTest:
    return UnfencedTest("a write past the fence", call="test", path="/nowhere")


def _asked(board_) -> tuple[threading.Thread, dict]:
    """`board_.current()` asked on a thread of its own; what it returned or raised."""
    got: dict = {}

    def ask_():
        try:
            got["value"] = board_.current()
        except BaseException as exc:  # noqa: BLE001 - the test reads it
            got["error"] = exc

    asker = threading.Thread(target=ask_, daemon=True)
    asker.start()
    return asker, got


def _run_ends(board_) -> bool:
    for _ in range(500):
        if board_.run is None:
            return True
        time.sleep(0.01)
    return False


def test_a_refusal_raised_in_a_failed_gather_s_handling_reaches_its_waiter(
        kit, monkeypatch):
    board_ = ph.Board(clock=Clock())

    def gather(token, *, git_pass):
        raise RuntimeError("the gather broke")

    def log_once(err, what):
        raise _refusal()

    monkeypatch.setattr(board_, "_gather", gather)
    monkeypatch.setattr(ph, "_log_once", log_once)
    asker, got = _asked(board_)
    asker.join(5)
    assert isinstance(got.get("error"), UnfencedTest)
    assert _run_ends(board_)


def test_a_refusal_in_taking_the_next_gather_s_token_reaches_its_waiter(
        kit, monkeypatch):
    monkeypatch.setattr(ph, "ANSWER_WITHIN_S", 30.0)
    monkeypatch.setattr(ph, "FIRST_ROWS_AFTER_S", 30.0)
    board_ = ph.Board(clock=Clock())
    started, go = _held(monkeypatch)
    first, _first_got = _asked(board_)
    assert started.wait(10)
    ask(QUIET, "Which ledger keeps the change made during the gather?")
    second, got = _asked(board_)
    for _ in range(500):
        if board_.next_run is not None:
            break
        time.sleep(0.01)
    assert board_.next_run is not None

    def take_token(memo):
        raise _refusal()

    monkeypatch.setattr(ph, "take_token", take_token)
    go.set()
    second.join(5)
    first.join(5)
    assert isinstance(got.get("error"), UnfencedTest)
    assert _run_ends(board_)


def test_a_refusal_in_telling_the_first_reading_reaches_the_waiter(kit, monkeypatch):
    board_ = ph.Board(clock=Clock())

    def publish(topic):
        if topic["reading"] is not None:
            raise _refusal()

    board_.publish = publish
    asker, got = _asked(board_)
    asker.join(5)
    assert isinstance(got.get("error"), UnfencedTest)
    assert _run_ends(board_)


def test_a_refusal_in_telling_the_finished_board_ends_the_gather_and_is_raised(
        kit, monkeypatch):
    board_ = ph.Board(clock=Clock())
    raised: list[BaseException] = []
    monkeypatch.setattr(threading, "excepthook", lambda args: raised.append(args.exc_value))

    def publish(topic):
        if topic["reading"] is None:
            raise _refusal()

    board_.publish = publish
    asker, got = _asked(board_)
    asker.join(5)
    assert got["value"]["state"] == "up"
    assert _run_ends(board_)
    assert [type(one) for one in raised] == [UnfencedTest]
    board_.publish = None
    ask(QUIET, "Which ledger keeps the change made after the refusal?")
    asker, got = _asked(board_)
    asker.join(5)
    texts = [one["text"] for one in got["value"]["waiting"]["questions"]]
    assert "Which ledger keeps the change made after the refusal?" in texts


def test_a_close_during_a_held_gather_does_not_wait_for_it(kit, monkeypatch):
    board_ = ph.Board(clock=Clock())
    started, go = _held(monkeypatch)
    asker = threading.Thread(target=board_.current, daemon=True)
    asker.start()
    assert started.wait(10)
    took = time.monotonic()
    board_.close()
    assert time.monotonic() - took < 1
    assert board_.run is not None and board_.closing is True
    go.set()
    asker.join(10)
    assert board_.queues == {} and board_.closing is False


def test_the_poller_outlives_a_failed_tick(kit, monkeypatch):
    board_ = ph.Board(clock=Clock())
    monkeypatch.setattr(ph, "PERIOD_S", 0.01)
    failures = []
    real = board_.kick

    def kick():
        if not failures:
            failures.append(1)
            raise OSError("a passing failure")
        real()

    monkeypatch.setattr(board_, "kick", kick)

    async def run():
        feed = ph._Feed(asyncio.get_running_loop(), board_)
        for _ in range(500):
            await asyncio.sleep(0.01)
            if board_.gathers:
                break
        feed.task.cancel()

    asyncio.run(run())
    board_.run and board_.run.done.wait(10)
    assert failures == [1]
    assert board_.gathers >= 1


def test_the_record_route_never_gathers(kit, made):
    board_ = ph.Board(clock=Clock())
    assert board_.record("step", BUSY, column="design") is None
    board_.current()
    ask(QUIET)
    made.clear()
    found = board_.record("step", BUSY, column="design")
    assert found["column"] == "design" and found["rev"]
    assert board_.record("card", QUIET)["name"] == QUIET
    assert made == [] and board_.gathers == 1


def test_a_closed_round_s_card_is_read_from_its_log_with_no_gather(kit):
    board_ = ph.Board(clock=Clock())
    append(kit / "archive", "round.closed")
    board_.current()
    found = board_.record("card", OTHER)
    assert found["ended"]["how"] == "closed"
    assert board_.gathers == 1


def test_a_huge_question_is_cut_and_its_record_with_it(kit):
    ask(QUIET, "x" * 50_000)
    board_ = ph.Board(clock=Clock())
    value = board_.current()
    [entry] = value["waiting"]["questions"]
    assert len(entry["text"]) == ph.TEXT_MAX_CHARS and entry["text"].endswith("…")
    assert entry["blocks"] == [] and entry["blocks_word"] == "all"
    found = board_.record("question", QUIET, item_id="Q1")
    assert len(found["item"]["text"]) == ph.TEXT_MAX_CHARS


# -- the strip ---------------------------------------------------------------------------

def _closed_rounds(kit, stamps_s: list[int]) -> list[str]:
    """One closed round per stamp, its act and log modification at that time.
    Returns their names in the order of `stamps_s`."""
    names = []
    for k, at_s in enumerate(stamps_s):
        name = f"kestrel/old-{k:02d}"
        opening.open_round(name, description="a placeholder round", by="planner",
                           flow="fix")
        round_dir = kit / f"old-{k:02d}"
        at = log.stamp(at_s)
        append(round_dir, "stage.declared", at=at, id="B1", repo="kestrel",
               branch="branch-b1", after=[])
        commission(round_dir, at=at)
        append(round_dir, "round.closed", at=at)
        os.utime(log.round_log(round_dir), ns=(at_s * 10**9, at_s * 10**9))
        names.append(name)
    return names


@pytest.mark.parametrize(("recent_count", "read_count"), [(7, 10), (13, 13)],
                         ids=["strip-needs-older-rounds", "feed-needs-more-than-strip"])
def test_the_strip_reads_a_closed_round_only_while_it_can_hold_an_act(
        kit, monkeypatch, capsys, recent_count, read_count):
    # Place the closed logs on both sides of the board's day and after the open round.
    now_s = int(time.time()) + 3 * board.DAY_S
    older = [now_s - 2 * board.DAY_S + 60 * k for k in range(16 - recent_count)]
    recent = [now_s - board.DAY_S // 2 + 60 * k for k in range(recent_count)]
    names = _closed_rounds(kit, older + recent)
    capsys.readouterr()
    stamp = log.stamp
    monkeypatch.setattr(log, "stamp",
                        lambda when_s=None: stamp(now_s if when_s is None else when_s))
    shown = []
    real = showing.show
    monkeypatch.setattr(showing, "show",
                        lambda name, **kwargs: shown.append(name) or real(name, **kwargs))
    clock = Clock()
    board_ = ph.Board(clock=clock)
    value = board_.current()
    clock.now_s += ph.GIT_PASS_S
    again = board_.current()
    assert board_.gathers == 2
    assert [name for name in shown if name in names] == names[::-1][:read_count]
    assert [act["round"] for act in value["acts"] if act["round"] in names] == (
        names[::-1][:recent_count])
    assert again["acts"] == value["acts"]
    every = [ph._make(name, board_.token.settings, board_.token.on_closed(),
                      read=board_.held.reading.get(name, {})) for name in board_.rows]
    every += [ph._make(name, board_.token.settings, board_.token.on_closed(), read={})
              for name in names]
    assert value["recent"] == ph.cut(board.strip(every))


# -- the value ---------------------------------------------------------------------------

def test_a_gather_writes_nothing(kit, tmp_path):
    index_file = paths.index_file()
    before = {path: path.read_bytes() for path in [index_file, *tmp_path.rglob("*.jsonl")]
              if path.exists()}
    ph.Board(clock=Clock()).current()
    after = {path: path.read_bytes() for path in [index_file, *tmp_path.rglob("*.jsonl")]
             if path.exists()}
    assert after == before


def test_each_round_s_step_and_counts_are_the_listing_s(kit):
    value = ph.Board(clock=Clock()).current()
    listed = {one["name"]: one for one in listing.rounds(refresh=False).data()["rounds"]}
    assert {one["name"] for one in value["rounds"]} == set(listed)
    for one in value["rounds"]:
        assert one["step"] == listed[one["name"]]["step"]
        assert one["counts"] == listed[one["name"]]["counts"]


def test_a_round_whose_design_moved_has_the_step_next_reads_not_the_listing_s(kit,
                                                                              capsys):
    verified(kit, QUIET)
    (kit / "ledger" / "design.md").write_text("# changed\n", encoding="utf-8")
    capsys.readouterr()
    value = ph.Board(clock=Clock()).current()
    [row] = [one for one in value["rounds"] if one["name"] == QUIET]
    [listed] = [one for one in listing.rounds(refresh=False).data()["rounds"]
                if one["name"] == QUIET]
    assert listed["step"] == {"step": "commission", "stage": "B1", "state": "ready"}
    assert row["step"] == {"step": "commission", "stage": "B1", "state": "waiting"}
    groups = next_step.read(QUIET)["groups"]
    assert ("commission", "B1", "waiting") in {
        (one["step"], one["stage"], one["state"]) for one in groups}
    assert row["group"] == "stuck"


def test_a_round_that_can_t_be_read_is_a_row_and_the_rest_stand(kit):
    with log.round_log(kit / "ledger").open("ab") as fh:
        fh.write(b"not an event\n")
    value = ph.Board(clock=Clock()).current()
    assert [one["name"] for one in value["unreadable"]] == [QUIET]
    assert {one["name"] for one in value["rounds"]} == {BUSY, OTHER}


def test_a_failed_read_of_the_open_builds_is_the_page_s_error_whole(kit, monkeypatch):
    def read(*args, **kwargs):
        raise RoundsError("git could not be run", "install git")

    monkeypatch.setattr(open_builds, "read", read)
    value = ph.Board(clock=Clock()).current()
    assert value["state"] == "error"
    assert value["detail"] == "git could not be run; install git"
    assert value["rounds"] == []


def test_the_parts_seen_is_what_seen_of_reads_with_the_one_reading(kit, monkeypatch):
    given = []
    real = checking.seen_of
    monkeypatch.setattr(checking, "seen_of", lambda *args, **kwargs: given.append(
        kwargs.get("read")) or real(*args, **kwargs))
    ph.Board(clock=Clock()).current()
    assert all(read is not None for read in given)


# -- how long building usually takes -----------------------------------------------------

BUILT = "kestrel/four-builds"


def _at(minute: int) -> str:
    return f"2026-11-27T10:{minute:02d}:00Z"


def _claim(round_dir, stage_id: str, role: str, minute: int,
           build: str = "0123456789abcdef") -> None:
    append(round_dir, "build.claimed", at=_at(minute), stage=stage_id, build=build,
           role=role, harness=None, session=None, act="a" * 16, sole=False)


def _four_builds(rounds_dir) -> None:
    """The round `BUILT`, its design of four stages verified: B1 being built, B2 handed
    over, B3 with no claim and B4 finished."""
    opening.open_round(BUILT, description="a placeholder round", by="planner")
    round_dir = rounds_dir / "four-builds"
    blocks = "".join(f'[[stage]]\nid = "B{k}"\nrepo = "kestrel"\nbranch = "branch-b{k}"\n'
                     'done_when = "tests"\nafter = []\n' for k in range(1, 5))
    (round_dir / "design.md").write_text(
        design_kit.with_rows(
            design_kit.with_round_line(f"# A design\n\n```toml rounds\n{blocks}```\n")),
        encoding="utf-8")
    freezing.freeze(BUILT, by="lead")
    (round_dir / "report-1.md").write_text(
        '# Report\n\n```toml rounds\nverdict = "publishable"\npass = "full"\n'
        'by = "checker"\nmodel = "m"\nkind = "design"\ndesign = 1\nexists = "searched"\n```\n',
        encoding="utf-8")
    verdicts.record(BUILT, round_dir / "report-1.md", by="checker")
    for k in range(1, 5):
        commission(round_dir, f"B{k}", at=_at(k))
    _claim(round_dir, "B1", "builder", 10)
    _claim(round_dir, "B2", "builder", 11)
    _claim(round_dir, "B2", "checker", 40)
    _claim(round_dir, "B4", "builder", 12)
    append(round_dir, "finish.done", at=_at(50), stage="B4", tip="1" * 40)


def _ended(rounds_dir, slug: str, ending: str, took_minutes: int, *,
           landing_at: str | None = None) -> None:
    """A round of `kestrel` with one build handed over after `took_minutes`, then
    ended by `ending`."""
    name = f"kestrel/{slug}"
    opening.open_round(name, description="a placeholder round", by="planner", flow="fix")
    round_dir = rounds_dir / slug
    append(round_dir, "stage.declared", at=_at(0), id="B1", repo="kestrel",
           branch="branch-b1", after=[])
    commission(round_dir, at=_at(1))
    _claim(round_dir, "B1", "builder", 2)
    _claim(round_dir, "B1", "checker", 2 + took_minutes)
    if ending == "round.dropped":
        append(round_dir, ending, at=_at(55), by="operator", record="comms:30")
    else:
        append(round_dir, "finish.done", at=landing_at or _at(50), stage="B1", tip="1" * 40)
        append(round_dir, ending, at=_at(55))


def test_every_line_serves_its_open_build_s_building(kit, capsys):
    _four_builds(kit)
    capsys.readouterr()
    value = ph.Board(clock=Clock()).current()
    [row] = [one for one in value["rounds"] if one["name"] == BUILT]
    by_stage = {line["stage"]: line["building"] for line in row["lines"]}
    assert by_stage == {
        "B1": {"started_at": _at(10), "handed_over_at": None},
        "B2": {"started_at": _at(11), "handed_over_at": _at(40)},
        "B3": {"started_at": None, "handed_over_at": None},
        "B4": None}
    for one in value["rounds"]:
        assert all("building" in line for line in one["lines"])
        if one["name"] in (QUIET, OTHER):
            assert [line["building"] for line in one["lines"]] == [None]
    [busy] = [one for one in value["rounds"] if one["name"] == BUSY]
    assert busy["lines"][0]["building"] == {"started_at": None, "handed_over_at": None}
    # B2, handed to its checker, and B4, finished, have build times: too few for a range.
    assert value["usual"] == {
        "kestrel": {"low_s": None, "high_s": None, "builds": 2, "needed": 20, "guess": False}}


def test_closed_and_dropped_rounds_count_in_the_usual_time(kit, capsys):
    _ended(kit, "shut", "round.closed", 10)
    _ended(kit, "gone", "round.dropped", 20)
    capsys.readouterr()
    value = ph.Board(clock=Clock()).current()
    assert value["usual"]["kestrel"]["builds"] == 2
    assert {one["name"] for one in value["rounds"]} == {BUSY, QUIET, OTHER}


@pytest.mark.parametrize("offset_hours", [None, 0, 3, -4])
def test_an_ended_round_has_its_bar_s_ends_and_its_landing_counts_in_the_usual_parts(
        kit, capsys, offset_hours):
    landing = None if offset_hours is None else ci_times.when(_at(50)).astimezone(
        timezone(timedelta(hours=offset_hours))).isoformat()
    _ended(kit, "shut", "round.closed", 10, landing_at=landing)
    _ended(kit, "gone", "round.dropped", 20)
    capsys.readouterr()
    value = ph.Board(clock=Clock()).current()
    ends = {one["name"]: (one["from_at"], one["to_at"]) for one in value["closed"]}
    opened = {one["name"]: next(event["at"] for event in log.read(log.round_log(
        kit / one["name"].partition("/")[2])) if event["type"] == "round.opened")
        for one in value["closed"]}
    # Its last landing, or its end where nothing landed.
    assert ends == {"kestrel/shut": (opened["kestrel/shut"], _at(50)),
                    "kestrel/gone": (opened["kestrel/gone"], _at(55))}
    # Only the build that landed counts, and one is too few for a value.
    usual = value["usual_parts"]
    assert usual["all"]["builds"] == usual["by_project"]["kestrel"]["builds"] == 1
    assert usual["all"]["took_s"] is None
    for one in value["rounds"]:
        assert one["spans"] and all(isinstance(line["times"], list) for line in one["lines"])
    assert ph._empty(log.stamp(0))["usual_parts"] == {
        "all": {"builds": 0, "needed": 5, "took_s": None,
                "parts": [{"part": part, "s": None, "builds": 0}
                          for part in ("building", "to-check", "checking", "fixing",
                                       "merging")]},
        "by_project": {}}


def test_a_bad_check_of_an_unrelated_build_keeps_the_round_and_its_readable_landing(kit):
    round_dir = kit / "billing-export"
    commission(round_dir, at=_at(1))
    append(round_dir, "finish.done", at=_at(50), stage="B1", tip="1" * 40)
    append(round_dir, "check.ran", at="yesterday", stage="B2", step="check",
           exit_code=0, commit="2" * 40)
    value = ph.Board(clock=Clock()).current()
    [row] = [one for one in value["rounds"] if one["name"] == BUSY]
    [line] = [one for one in row["lines"] if one["stage"] == "B1"]
    assert line["times"][-1]["to_at"] == _at(50)
    assert value["usual_parts"]["all"]["builds"] == 1


def test_twenty_builds_give_the_range_and_an_unreadable_round_holds_up_nothing(
        kit, capsys):
    for k in range(20):
        _ended(kit, f"old-{k:02d}", "round.closed", 10 + k)
    with log.round_log(kit / "ledger").open("ab") as fh:
        fh.write(b"not an event\n")
    capsys.readouterr()
    value = ph.Board(clock=Clock()).current()
    assert [one["name"] for one in value["unreadable"]] == [QUIET]
    # Ten to 29 minutes: the cuts are 11.1 and 27.9 minutes, rounded out to 10 and 30.
    assert value["usual"] == {
        "kestrel": {"low_s": 600, "high_s": 1800, "builds": 20, "needed": 20, "guess": False}}


def test_the_value_in_state_error_has_no_usual_time(kit, monkeypatch):
    def read(*args, **kwargs):
        raise RoundsError("git could not be run", "install git")

    monkeypatch.setattr(open_builds, "read", read)
    value = ph.Board(clock=Clock()).current()
    assert (value["state"], value["usual"]) == ("error", {})
    assert ph._empty(log.stamp(0))["usual"] == {}


def test_a_hand_over_in_one_round_changes_the_usual_time_and_no_other_round_s_rev(kit):
    board_ = ph.Board(clock=Clock())
    before = board_.current()
    _claim(kit / "billing-export", "B1", "builder", 10)
    _claim(kit / "billing-export", "B1", "checker", 30)
    after = board_.current()
    assert before["usual"]["kestrel"]["builds"] == 0
    assert after["usual"]["kestrel"]["builds"] == 1

    def revs(value):
        return {one["name"]: one["rev"] for one in value["rounds"]}

    assert revs(after)[OTHER] == revs(before)[OTHER]
    assert revs(after)[QUIET] == revs(before)[QUIET]
    assert revs(after)[BUSY] != revs(before)[BUSY]


def test_a_gather_folds_no_log_for_the_usual_time_when_the_rows_are_fresh(
        kit, monkeypatch, capsys):
    from moxi_rounds import index

    _ended(kit, "shut", "round.closed", 10)
    _claim(kit / "billing-export", "B1", "builder", 10)
    listing.projects()  # brings every row up to its log
    capsys.readouterr()
    derived = []
    real = index._derive
    monkeypatch.setattr(index, "_derive", lambda *args: derived.append(args[1]) or real(
        *args))
    value = ph.Board(clock=Clock()).current()
    assert value["usual"]["kestrel"]["builds"] == 1
    assert derived == []


# -- the guess while a project has too few builds ----------------------------------------

#: The guess's part of an entry, for a small project with too few build times.
GUESSED = {"low_s": 300, "high_s": 2700, "guess": True}


@pytest.fixture
def kestrel_git(kit, _git_template):
    """kestrel's root a git repo of one commit on `main`, its target; returns it."""
    root = Path.home() / "roots" / "kestrel"
    shutil.rmtree(root)
    shutil.copytree(_git_template, root, symlinks=True)
    return GitRepo(root)


@pytest.fixture
def counts(monkeypatch):
    """The commits whose files git counted, in order."""
    found: list[str] = []
    real = gitreads.Git._file_count

    def counting(self, commit):
        found.append(commit)
        return real(self, commit)

    monkeypatch.setattr(gitreads.Git, "_file_count", counting)
    gitreads._MEMO.clear()
    yield found
    gitreads._MEMO.clear()


def test_a_new_project_s_first_build_with_its_builder_is_served_the_guess(
        kit, kestrel_git, counts):
    _claim(kit / "billing-export", "B1", "builder", 10)
    value = ph.Board(clock=Clock()).current()
    assert value["usual"] == {"kestrel": {"builds": 0, "needed": 20, **GUESSED}}
    assert counts == [kestrel_git.rev()]


def test_files_are_counted_once_per_commit_and_again_at_a_new_head(
        kit, kestrel_git, counts, capsys):
    _four_builds(kit)
    capsys.readouterr()
    first = ph.Board(clock=Clock()).current()
    assert first["usual"]["kestrel"] == {"builds": 2, "needed": 20, **GUESSED}
    ph.Board(clock=Clock()).current()
    assert counts == [kestrel_git.rev()]
    later = kestrel_git.commit("more.txt")
    ph.Board(clock=Clock()).current()
    assert counts == [counts[0], later]


def test_nothing_is_counted_with_no_build_still_with_its_builder(
        kit, kestrel_git, counts):
    # B1 of billing-export has no claim: it is not being built.
    value = ph.Board(clock=Clock()).current()
    assert value["usual"]["kestrel"] == {"low_s": None, "high_s": None, "builds": 0,
                                         "needed": 20, "guess": False}
    _claim(kit / "billing-export", "B1", "builder", 10)
    _claim(kit / "billing-export", "B1", "checker", 30)
    value = ph.Board(clock=Clock()).current()
    assert value["usual"]["kestrel"]["guess"] is False
    assert counts == []


def test_nothing_is_counted_for_a_project_with_twenty_builds(
        kit, kestrel_git, counts, capsys):
    for k in range(20):
        _ended(kit, f"old-{k:02d}", "round.closed", 10 + k)
    _claim(kit / "billing-export", "B1", "builder", 10)
    capsys.readouterr()
    value = ph.Board(clock=Clock()).current()
    assert value["usual"] == {
        "kestrel": {"low_s": 600, "high_s": 1800, "builds": 20, "needed": 20,
                    "guess": False}}
    assert counts == []


@pytest.mark.parametrize("broken", ["no-commit", "no-repo", "git-fails"])
def test_a_repo_that_can_t_be_counted_gets_no_guess_and_the_gather_goes_on(
        kit, kestrel_git, monkeypatch, broken):
    def failing(self, commit):
        raise gitreads.GitError(["git", "ls-tree"], "exited 128")

    if broken == "git-fails":
        monkeypatch.setattr(gitreads.Git, "_file_count", failing)
    else:
        # Moved, not removed: Windows refuses to delete git's read-only object files.
        kestrel_git.root.rename(Path.home() / "kestrel-gone")
    if broken == "no-commit":
        kestrel_git.root.mkdir()
        kestrel_git.git("init", "-q", "-b", "main")
    _claim(kit / "billing-export", "B1", "builder", 10)
    value = ph.Board(clock=Clock()).current()
    assert value["state"] == "up"
    assert {one["name"] for one in value["rounds"]} == {BUSY, QUIET, OTHER}
    assert value["usual"] == {"kestrel": {"low_s": None, "high_s": None, "builds": 0,
                                          "needed": 20, "guess": False}}
    [busy] = [one for one in value["rounds"] if one["name"] == BUSY]
    assert busy["lines"][0]["building"] == {"started_at": _at(10), "handed_over_at": None}
