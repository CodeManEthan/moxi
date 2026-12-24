"""The queue's walk by urgency level: each job tied to a build (by the round and stage of
its `round_step`) stands at its build's level and rank, read from rounds once per round;
a job of a parked build is passed over and one whose level can't be read waits in its
place; `queue add --level` gives a job with no build a level; and with no level anywhere
the walk is the one it was."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from moxi import exit as codes

from moxi_launcher import (cli, levels_read, queue, queue_store, round_step, share, store,
                           tick)
from test_round_step import Rounds
from test_tick import Launcher, Teller, Usage, end_row, write_rotation

ROUND, OTHER = "p/r", "p/other"
T0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)

#: The levels rounds ships, as `levels()` gives them.
SHIPPED = [
    {"name": "critical", "order": 1, "runs": "alone", "plain": False, "asks": True,
     "doc": "runs through CI by itself, first; every other batch waits"},
    {"name": "priority", "order": 2, "runs": "batched", "plain": False, "asks": False,
     "doc": "first in the builder queue, the check line and the lander, batched as usual"},
    {"name": "normal", "order": 3, "runs": "batched", "plain": True, "asks": False,
     "doc": "the back of the line"},
    {"name": "low", "order": 4, "runs": "batched", "plain": False, "asks": False,
     "doc": "behind every normal build, even ones added later"},
    {"name": "parked", "order": 5, "runs": "never", "plain": False, "asks": False,
     "doc": "sits in every line; never builds, lands or launches until released"},
]
#: The same kinds of level under other names and orders.
RENAMED = [
    {"name": "rush", "order": 10, "runs": "batched", "plain": False, "asks": False,
     "doc": "ahead"},
    {"name": "ask-me", "order": 5, "runs": "alone", "plain": False, "asks": True,
     "doc": "asks"},
    {"name": "usual", "order": 20, "runs": "batched", "plain": True, "asks": False,
     "doc": "the rest"},
    {"name": "later", "order": 30, "runs": "batched", "plain": False, "asks": False,
     "doc": "behind"},
    {"name": "shelf", "order": 40, "runs": "never", "plain": False, "asks": False,
     "doc": "never runs"},
]


def at_level(name: str, rank: int = 0, *, levels=None, runs: str | None = None,
             order: float | None = None, old_urgent: bool = False) -> dict:
    """`build_levels()`'s answer for a build at `name`, as rounds gives it."""
    table = {one["name"]: one for one in (levels or SHIPPED)}
    plain = next(one for one in (levels or SHIPPED) if one["plain"])
    level = table.get(name)
    found_order = order if order is not None else (level["order"] if level else
                                                   plain["order"])
    side = ("plain" if found_order == plain["order"] else
            "before" if found_order < plain["order"] else "after")
    return {"level": name,
            "as_set": {"runs": runs or (level["runs"] if level else "batched"),
                       "lands_while_paused": False, "side": side},
            "order": found_order, "rank": rank, "configured": level is not None,
            "old_urgent": old_urgent}


OLD_URGENT = at_level("normal", old_urgent=True)


class LevelRounds(Rounds):
    """rounds' read API with its two level calls (interface 11): `levels()` gives
    `configured`, or raises `levels_error`; `build_levels()` answers from `answers` and
    raises for a round in `broken`. Each call is kept in `calls`."""

    def __init__(self, step_dir, configured=None) -> None:
        super().__init__(step_dir)
        self.configured = list(configured or SHIPPED)
        self.answers: dict[tuple[str, str], dict | None] = {}
        self.broken: dict[str, Exception] = {}
        self.levels_error: Exception | None = None
        self.calls: list[tuple] = []

    def levels(self):
        self.calls.append(("levels",))
        if self.levels_error is not None:
            raise self.levels_error
        return [dict(one) for one in self.configured]

    def build_levels(self, stages):
        stages = [tuple(one) for one in stages]
        self.calls.append(("build_levels", tuple(stages)))
        for name, _ in stages:
            if name in self.broken:
                raise self.broken[name]
        return [self.answers.get(one) for one in stages]

    def level_calls(self) -> list[tuple]:
        return [one for one in self.calls if one[0] == "build_levels"]


class NoRound(Exception):
    """rounds' refusal for a round it doesn't know."""


class Unreadable(Exception):
    """rounds' refusal for a round whose log can't be read."""


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True})
    monkeypatch.setattr(tick, "claude_stable_prefix_supported", lambda: True)


#: The folder each test's jobs work in, one per job (`make`).
WORK: dict[str, Path] = {}


@pytest.fixture(autouse=True)
def one_project(monkeypatch):
    """Every folder is in project `p`, the project of `ROUND` and `OTHER`: the walk this
    file pins is the order inside one project."""
    monkeypatch.setattr(share, "installed_for_paths",
                        lambda: lambda paths: dict.fromkeys(paths, "p"))


@pytest.fixture(autouse=True)
def work_root(tmp_path):
    """Each job's folder under the test's own, and an entry in rotation to run them."""
    WORK["root"] = tmp_path / "work"
    WORK["root"].mkdir()
    (tmp_path / "make.md").write_text("Do it.\n")
    WORK["brief"] = tmp_path / "make.md"
    write_rotation(("a1", "claude", 1))
    yield WORK["root"]
    WORK.clear()


@pytest.fixture
def step_dir(tmp_path):
    path = tmp_path / "worktree"
    path.mkdir()
    return path


@pytest.fixture
def rounds(monkeypatch, step_dir):
    """rounds with levels, as installed: the command-line reads use it too."""
    found = LevelRounds(step_dir)
    monkeypatch.setattr(round_step, "rounds_api", lambda: found)
    return found


@pytest.fixture
def brief(tmp_path):
    path = tmp_path / "job.md"
    path.write_text("Do the work.\n")
    return path


# -- helpers ---------------------------------------------------------------------------


def make(job_id: str, *, state: str = "waiting", tie: tuple[str, str] | None = None,
         urgent: bool = False, level: str | None = None, rank: int | None = None,
         held_from: str | None = None) -> queue_store.Job:
    """A job added as `queue add` adds one, then tied to `tie`, given `level` and `rank`
    as stored settings, and set to `state`, by hand."""
    work = WORK["root"] / job_id
    work.mkdir()
    said = queue.add(queue.Asked(brief_file=str(WORK["brief"]), job_id=job_id,
                                 cwd=str(work), caller_cwd=str(work), harness="claude",
                                 one_per=queue.ONE_PER[1], urgent=urgent), rounds=None)
    settings = dict(said.data["job"]["settings"])
    if tie is not None:
        settings[round_step.ROUND_STEP] = {"round": tie[0], "stage": tie[1],
                                           "step": "build", "role": "builder"}
    if level is not None:
        settings[levels_read.LEVEL] = level
    if rank is not None:
        settings[levels_read.RANK] = rank
    if held_from is not None:
        settings["held_from"] = held_from
    conn = store.connect()
    try:
        job = queue_store.find(conn, job_id)
        return queue_store.update(conn, job.seq, state=state, settings=settings)
    finally:
        conn.close()


def jobs() -> list[queue_store.Job]:
    conn = store.connect()
    try:
        return queue_store.jobs(conn)
    finally:
        conn.close()


def find(job_id: str) -> queue_store.Job:
    conn = store.connect()
    try:
        return queue_store.find(conn, job_id)
    finally:
        conn.close()


def first(*job_ids: str) -> None:
    conn = store.connect()
    try:
        queue_store.write_first_ranks(conn, job_ids)
    finally:
        conn.close()


def ids(found) -> list[str]:
    return [job.job_id for job in found]


def todays_walk(found: list[queue_store.Job]) -> list[queue_store.Job]:
    """The walk as it was before levels: continuations, then waiting jobs, each urgent
    first, then those moved first by their rank, then added order."""
    def key(job):
        rank = job.first_rank
        return (not job.urgent, rank is None, rank if rank is not None else 0, job.seq)
    return (sorted((job for job in found if job.state == "continuing"), key=key)
            + sorted((job for job in found if job.state == "waiting"), key=key))


def run_tick(rounds_api, *, at: datetime | None = None, teller=None, launcher=None):
    return tick.tick(room_api=Usage(), teller=teller, launch=launcher or Launcher(),
                     at=at, rounds_api=rounds_api, check_api=None)


def events_of(kind: str) -> list[queue_store.QueueEvent]:
    conn = store.connect()
    try:
        return [one for one in queue_store.events_log(conn) if one.kind == kind]
    finally:
        conn.close()


def notices_with(words: str) -> list[queue_store.QueueEvent]:
    return [one for one in events_of("notice") if words in one.detail.get("text", "")]


def cli_run(capsys, *argv: str) -> tuple[int, str, str]:
    code = cli.main(["queue", *argv])
    out = capsys.readouterr()
    return code, out.out, out.err


def waiting_lines(output: str) -> list[str]:
    return output.split("waiting:\n", 1)[1].split("\nended:", 1)[0].splitlines()


def add_cli(capsys, brief, *argv: str) -> dict:
    code, out, err = cli_run(capsys, "add", "--brief-file", str(brief), *argv, "--json")
    assert code == codes.OK, err
    return json.loads(out)


def mixed_set() -> None:
    """Continuing and waiting jobs, urgent and not, moved first and not, tied and not;
    the tied ones to builds of `ROUND`."""
    make("c-plain", state="continuing")
    make("c-urgent", state="continuing", urgent=True)
    make("w-plain")
    make("w-tied", tie=(ROUND, "B1"))
    make("w-urgent", urgent=True)
    make("w-tied-urgent", tie=(ROUND, "B2"), urgent=True)
    make("w-moved")
    make("w-old-urgent", tie=(ROUND, "B3"))
    make("c-tied", state="continuing", tie=(ROUND, "B4"))
    make("w-last")
    make("w-urgent-moved", urgent=True)
    make("held-one", state="held", held_from="waiting")
    first("w-moved", "w-urgent-moved")


# -- today's walk --------------------------------------------------------------------------


def test_with_no_level_anywhere_the_walk_is_todays(rounds):
    mixed_set()
    found = jobs()
    rounds.answers[(ROUND, "B3")] = OLD_URGENT
    expected = ids(todays_walk(found))
    assert ids(queue_store.walk_order(found)) == expected
    assert ids(queue_store.walk_order(found, levels_read.Reader(None).place(found))) \
        == expected
    assert ids(queue_store.walk_order(found, levels_read.Reader(rounds).place(found))) \
        == expected
    rounds.answers.clear()
    assert ids(queue_store.walk_order(found, levels_read.Reader(rounds).place(found))) \
        == expected
    # A waiting urgent job stays behind every continuing one.
    assert expected.index("w-urgent") > max(expected.index(one) for one in
                                            ("c-plain", "c-urgent", "c-tied"))
    assert queue_store.positions(found, levels_read.Reader(rounds).place(found)) \
        == queue_store.positions(found)


def test_list_show_and_add_print_the_same_lines_with_rounds_as_without(
        rounds, brief, capsys, tmp_path):
    mixed_set()
    rounds.answers[(ROUND, "B3")] = OLD_URGENT
    with_levels = tick.listing(levels=levels_read.Reader(rounds))
    without = tick.listing(levels=levels_read.Reader(None))
    assert with_levels.lines == without.lines
    assert [{k: v for k, v in row.items() if k not in ("level", "rank", "level_read")}
            for row in with_levels.data["waiting"]] == [
        {k: v for k, v in row.items() if k not in ("level", "rank", "level_read")}
        for row in without.data["waiting"]]
    for job_id in ("w-tied", "w-old-urgent", "c-tied", "w-moved", "held-one"):
        assert queue.show(job_id, levels=levels_read.Reader(rounds)).lines == \
            queue.show(job_id, levels=levels_read.Reader(None)).lines
    work = tmp_path / "new"
    work.mkdir()
    said = queue.add(queue.Asked(brief_file=str(brief), job_id="new", cwd=str(work),
                                 caller_cwd=str(tmp_path)), rounds=rounds)
    queue.remove("new")
    plain = queue.add(queue.Asked(brief_file=str(brief), job_id="new", cwd=str(work),
                                  caller_cwd=str(tmp_path)), rounds=None)
    assert said.lines == plain.lines
    assert said.lines[0].endswith("; 12 ahead of it")


# -- the key -------------------------------------------------------------------------------


def test_the_key_puts_level_then_rank_then_group_urgent_first_and_added_order(rounds):
    make("normal-cont", state="continuing", tie=(ROUND, "B1"))
    make("critical-waiting", tie=(ROUND, "B2"))
    make("priority-1", tie=(ROUND, "B3"))
    make("priority-5", tie=(ROUND, "B4"))
    make("low-early", tie=(ROUND, "B5"))
    make("normal-late")
    make("between", tie=(ROUND, "B6"))
    make("p1-urgent", tie=(ROUND, "B3"), urgent=True)
    make("p1-cont", state="continuing", tie=(ROUND, "B3"))
    make("p1-moved", tie=(ROUND, "B3"))
    make("p1-last", tie=(ROUND, "B3"))
    first("p1-moved")
    rounds.answers.update({
        (ROUND, "B2"): at_level("critical"),
        (ROUND, "B3"): at_level("priority", 1),
        (ROUND, "B4"): at_level("priority", 5),
        (ROUND, "B5"): at_level("low"),
        (ROUND, "B6"): at_level("gone", order=2.5),
    })
    found = jobs()
    walked = ids(queue_store.walk_order(found, levels_read.Reader(rounds).place(found)))
    assert walked == ["critical-waiting", "priority-5", "p1-cont", "p1-urgent",
                      "p1-moved", "priority-1", "p1-last", "between", "normal-cont",
                      "normal-late", "low-early"]


def test_the_levels_are_read_once_per_round_for_every_stage_asked(rounds):
    make("a", tie=(ROUND, "B1"))
    make("b", tie=(ROUND, "B2"))
    make("c", tie=(OTHER, "B1"))
    make("d")
    reader = levels_read.Reader(rounds)
    reader.place(jobs())
    reader.place(jobs())
    assert rounds.level_calls() == [("build_levels", ((ROUND, "B1"), (ROUND, "B2"))),
                                    ("build_levels", ((OTHER, "B1"),))]
    assert rounds.calls.count(("levels",)) == 1


def test_a_round_step_with_no_stage_ties_to_nothing(rounds):
    job = make("own-step")
    conn = store.connect()
    try:
        job = queue_store.update(conn, job.seq, settings={
            **job.settings, round_step.ROUND_STEP: {"round": ROUND, "stage": None,
                                                    "step": "plan"}})
    finally:
        conn.close()
    assert levels_read.tie(job) is None
    assert levels_read.Reader(rounds).placed(job) == levels_read.PLAIN
    assert rounds.calls == []


# -- the pick ------------------------------------------------------------------------------


def test_a_job_of_a_critical_build_added_last_launches_first(rounds, brief, tmp_path):
    make("one")
    make("two", state="continuing")
    make("three", urgent=True)
    make("hot", tie=(ROUND, "B9"))
    rounds.answers[(ROUND, "B9")] = at_level("critical")
    launcher = Launcher()
    run_tick(rounds, launcher=launcher)
    assert find("hot").state in ("launching", "running")
    assert [find(one).state for one in ("one", "two", "three")] == [
        "waiting", "continuing", "waiting"]


def test_a_fix_job_added_with_its_build_walks_at_the_builds_level(
        rounds, brief, tmp_path, capsys):
    make("earlier")
    rounds.answers[(ROUND, "B2")] = at_level("priority")
    said = queue.add(queue.Asked(brief_file=str(brief), caller_cwd=str(tmp_path),
                                 job_id="fix", round=ROUND, stage="B2", step="fix",
                                 harness="claude"))
    assert said.data["ahead"] == 0
    waiting = tick.listing().data["waiting"]
    assert [row["job_id"] for row in waiting] == ["fix", "earlier"]
    assert waiting[0]["level"] == "priority"
    code, out, _ = cli_run(capsys, "list")
    assert "  fix  waiting, priority, position 1 of 2" in out


def test_the_check_job_the_tick_queues_walks_at_its_builds_level(
        rounds, brief, tmp_path, step_dir, monkeypatch):
    from test_queued_check import CheckDue

    monkeypatch.setattr(tick._Tick, "_start_command",
                        lambda self, job, *, request_id=None: None)
    queue.add(queue.Asked(brief_file=str(brief), caller_cwd=str(tmp_path), job_id="b",
                          round=ROUND, stage="B2", step="build", harness="claude"))
    check = CheckDue(step_dir)
    tick.tick(room_api=Usage(), teller=None, launch=Launcher(), rounds_api=rounds,
              check_api=check)
    end_row(find("b").request_id, 0)
    rounds.answers[(ROUND, "B2")] = at_level("low")
    tick.tick(room_api=Usage(), teller=None, launch=Launcher(), rounds_api=rounds,
              check_api=check)
    make("plain")
    [added] = [job for job in jobs() if job.is_command]
    assert levels_read.tie(added) == (ROUND, "B2")
    waiting = tick.listing().data["waiting"]
    assert [row["job_id"] for row in waiting] == ["plain", added.job_id]
    assert waiting[1]["level"] == "low"


# -- a job's own urgent mark ---------------------------------------------------------------


def test_a_tied_jobs_own_urgent_mark_orders_it_within_its_builds_level_only(
        rounds, brief, tmp_path):
    rounds.answers[(ROUND, "B2")] = at_level("low")
    rounds.answers[(ROUND, "B3")] = OLD_URGENT
    make("plain")
    for job_id, stage, urgent in (("low-plain", "B2", False), ("low-urgent", "B2", True),
                                  ("old-urgent-build", "B3", False)):
        said = queue.add(queue.Asked(brief_file=str(brief), caller_cwd=str(tmp_path),
                                     job_id=job_id, round=ROUND, stage=stage,
                                     step="fix", harness="claude", urgent=urgent))
        assert said.data["job"]["settings"].get("urgent") is (True if urgent else None)
    found = jobs()
    assert ids(queue_store.walk_order(found, levels_read.Reader(rounds).place(found))) \
        == ["plain", "old-urgent-build", "low-urgent", "low-plain"]


# -- parked --------------------------------------------------------------------------------


def test_a_parked_builds_job_is_never_picked_nor_told_a_stall_and_shows_no_position(
        rounds, brief, tmp_path, capsys):
    job = make("sitting", tie=(ROUND, "B4"))
    conn = store.connect()
    try:
        queue_store.update(conn, job.seq, reason="full a1", settings={
            **job.settings, "waits_since": "2026-11-01T00:00:00.000000Z",
            "no_entry_since": "2026-11-01T00:00:00.000000Z"})
        before = len(queue_store.events(conn, job.seq))
    finally:
        conn.close()
    rounds.answers[(ROUND, "B4")] = at_level("parked")
    teller = Teller()
    for hours in (0, 2, 4):
        run_tick(rounds, at=T0 + timedelta(hours=hours), teller=teller)
        found = find("sitting")
        assert (found.state, found.reason) == ("waiting", None)
        assert "waits_since" not in found.settings
        assert "no_entry_since" not in found.settings
    conn = store.connect()
    try:
        assert len(queue_store.events(conn, job.seq)) == before
    finally:
        conn.close()
    assert not any("wait on" in text for _, _, text in teller.sent)
    code, out, _ = cli_run(capsys, "list")
    assert waiting_lines(out) == [
        "  sitting  waiting, no position, work build, harness claude, project p: p/r B4 is "
        "at level parked"]
    row = tick.listing().data["waiting"][0]
    assert (row["position"], row["reason"], row["level"], row["rank"], row["level_read"]) \
        == (None, "p/r B4 is at level parked", "parked", 0, True)
    assert tick.listing().data["walked"] == 0
    shown = queue.show("sitting")
    assert "  order: p/r B4 is at level parked, no position, added order" in shown.lines
    assert "  level: parked, rank 0 (build p/r B4)" in shown.lines
    assert shown.data["reason"] == "p/r B4 is at level parked"


def test_a_parked_job_is_picked_in_the_first_tick_after_its_build_moves(rounds):
    make("sitting", tie=(ROUND, "B4"))
    make("held", tie=(ROUND, "B4"))
    queue.hold("held")
    make("cont", state="continuing", tie=(ROUND, "B4"))
    rounds.answers[(ROUND, "B4")] = at_level("parked")
    run_tick(rounds)
    assert [find(one).state for one in ("sitting", "held", "cont")] == [
        "waiting", "held", "continuing"]
    rounds.answers[(ROUND, "B4")] = None
    run_tick(rounds)
    assert find("cont").state in ("launching", "running")
    assert find("held").state == "held"
    assert find("sitting").state == "waiting"


def test_never_is_read_from_what_the_level_declared_when_it_was_set(rounds):
    write_rotation(("a1", "claude", 2))
    make("gone-parked", tie=(ROUND, "B1"))
    make("parked-now-runs", tie=(ROUND, "B2"))
    rounds.configured = [one for one in SHIPPED if one["name"] != "parked"]
    rounds.answers[(ROUND, "B1")] = at_level("shelved", runs="never", order=3.5)
    rounds.answers[(ROUND, "B2")] = at_level("low", runs="never")
    run_tick(rounds)
    assert find("gone-parked").state == "waiting"
    assert find("parked-now-runs").state == "waiting"
    rounds.answers[(ROUND, "B2")] = at_level("parked", runs="batched", order=5)
    run_tick(rounds)
    assert find("parked-now-runs").state in ("launching", "running")


def test_no_parked_job_reaches_the_displacement_pass(rounds, monkeypatch):
    make("sitting", tie=(ROUND, "B4"))
    make("plain")
    rounds.answers[(ROUND, "B4")] = at_level("parked")
    given = []
    monkeypatch.setattr(tick._Tick, "_displace",
                        lambda self, order, running, places: given.append(ids(order)))
    run_tick(rounds)
    assert given == [["plain"]]


def test_the_pull_neither_removes_a_parked_builds_job_nor_adds_another(
        rounds, brief, tmp_path):
    rounds.rows = [{"round": ROUND, "stage": "B4", "step": "build", "brief": str(brief),
                    "brief_sha256": None, "harness": "claude"}]
    rounds.answers[(ROUND, "B4")] = at_level("parked")
    for _ in range(3):
        run_tick(rounds)
    pulled = [job for job in jobs() if job.settings.get(queue.PULLED)]
    assert [(job.state, levels_read.tie(job)) for job in pulled] == [
        ("waiting", (ROUND, "B4"))]
    assert events_of("removed") == []


# -- unread --------------------------------------------------------------------------------


def test_a_round_that_cant_be_read_keeps_its_jobs_in_place_and_is_told_once(
        rounds, monkeypatch):
    write_rotation(("a1", "claude", 3))
    make("lost-1", tie=(ROUND, "B1"))
    make("lost-2", tie=(ROUND, "B2"))
    make("other", tie=(OTHER, "B1"))
    make("plain")
    rounds.broken[ROUND] = NoRound("p/r is not open")
    teller = Teller()
    for minute in range(3):
        rounds.calls.clear()
        done = run_tick(rounds, at=T0 + timedelta(minutes=minute), teller=teller)
        asked = [one[1][0][0] for one in rounds.level_calls()]
        assert sorted(asked) == ([OTHER, ROUND] if minute == 0 else [ROUND])
    assert "2 job(s) not picked: p/r can't be read (NoRound)" in done.lines
    assert [find(one).state for one in ("lost-1", "lost-2")] == ["waiting", "waiting"]
    assert find("other").state in ("launching", "running")
    assert find("plain").state in ("launching", "running")
    [unread] = events_of("levels-unread")
    assert (unread.job_id, unread.detail["round"], unread.detail["kind"]) == (
        None, ROUND, "NoRound")
    [told] = notices_with("the levels of p/r can't be read")
    assert told.detail["to"] == []
    code_lines = tick.listing().data["waiting"]
    assert [(row["job_id"], row["reason"], row["level_read"]) for row in code_lines] == [
        ("lost-1", "level unread: p/r B1", False), ("lost-2", "level unread: p/r B2", False)]
    rounds.broken[ROUND] = Unreadable("its log can't be read")
    run_tick(rounds, at=T0 + timedelta(minutes=5), teller=teller)
    assert len(events_of("levels-unread")) == 2
    assert len(notices_with("the levels of p/r can't be read")) == 2
    del rounds.broken[ROUND]
    run_tick(rounds, at=T0 + timedelta(minutes=6), teller=teller)
    assert find("lost-1").state in ("launching", "running")


def test_levels_that_cant_be_read_hold_every_tied_job_once_and_none_else(rounds):
    write_rotation(("a1", "claude", 3))
    make("tied", tie=(ROUND, "B1"))
    make("own", level="priority")
    make("plain")
    rounds.levels_error = RuntimeError("the config can't be read")
    for minute in range(3):
        run_tick(rounds, at=T0 + timedelta(minutes=minute))
    assert find("tied").state == "waiting"
    assert find("own").state in ("launching", "running")
    assert find("plain").state in ("launching", "running")
    [unread] = events_of("levels-unread")
    assert (unread.detail["round"], unread.detail["kind"], unread.detail["jobs"]) == (
        None, "RuntimeError", ["tied"])
    assert len(notices_with("rounds' urgency levels can't be read")) == 1
    assert rounds.level_calls() == []


# -- the order shown -----------------------------------------------------------------------


def test_list_show_first_and_add_count_as_the_pick_walks(rounds, brief, tmp_path, capsys):
    write_rotation(("a1", "claude", 9))
    make("plain-1")
    make("cont", state="continuing")
    make("low", tie=(ROUND, "B5"))
    make("crit", tie=(ROUND, "B1"))
    make("prio-2", tie=(ROUND, "B2"))
    make("prio-0", tie=(ROUND, "B3"))
    make("parked", tie=(ROUND, "B4"))
    make("plain-2", urgent=True)
    rounds.answers.update({(ROUND, "B1"): at_level("critical"),
                           (ROUND, "B2"): at_level("priority", 2),
                           (ROUND, "B3"): at_level("priority"),
                           (ROUND, "B4"): at_level("parked"),
                           (ROUND, "B5"): at_level("low")})
    walk = ["crit", "prio-2", "prio-0", "cont", "plain-2", "plain-1", "low"]
    code, out, _ = cli_run(capsys, "list")
    lines = waiting_lines(out)
    assert [line.split()[0] for line in lines] == [*walk[:6], "low", "parked"]
    assert lines[0] == ("  crit  waiting, critical, position 1 of 7, work build, harness "
                        "claude, project p")
    assert lines[1] == ("  prio-2  waiting, priority/2, position 2 of 7, work build, "
                        "harness claude, project p")
    assert lines[4] == ("  plain-2  waiting, urgent, position 5 of 7, work build, harness "
                        "claude, project p")
    for n, job_id in enumerate(walk, start=1):
        assert queue.show(job_id).data["position"] == n
    assert "  level: priority, rank 2 (build p/r B2)" in queue.show("prio-2").lines
    moved = queue.move_first(["low", "plain-1"])
    assert moved.lines == ("moved first: low (position 7 of 7), "
                           "plain-1 (position 6 of 7)",)
    assert "  order: position 6 of 7, moved first (2nd)" in queue.show("plain-1").lines
    new = make("new")
    assert queue_store.walk_key(new) > queue_store.walk_key(find("plain-1"))
    queue.remove("new")
    said = queue.add(queue.Asked(brief_file=str(brief), job_id="new", harness="claude",
                                 cwd=str(tmp_path / "work" / "new"),
                                 caller_cwd=str(tmp_path)))
    assert said.data["ahead"] == 6
    assert queue.show("new").data["position"] == 7
    done = run_tick(rounds)
    assert [one["job"] for one in done.data["launched"]] == [
        *walk[:6], "new", "low"]


def test_queue_add_says_when_its_build_is_parked(rounds, brief, tmp_path):
    rounds.answers[(ROUND, "B4")] = at_level("parked")
    said = queue.add(queue.Asked(brief_file=str(brief), caller_cwd=str(tmp_path),
                                 job_id="fix", round=ROUND, stage="B4", step="fix",
                                 harness="claude"))
    assert said.lines[1] == "fix is not picked while p/r B4 is at level parked"


# -- --level -------------------------------------------------------------------------------


@pytest.mark.parametrize("command", [False, True])
def test_level_is_taken_for_a_job_with_no_build_with_and_without_rank(
        rounds, brief, tmp_path, capsys, command):
    make("plain")
    kind = ("--command", "--", "true") if command else ()
    for job_id, extra in (("p0", ()), ("p3", ("--rank", "3"))):
        argv = ["add", *(() if command else ("--brief-file", str(brief))), "--id", job_id,
                "--level", "priority", *extra, "--json", *kind]
        code, out, err = cli_run(capsys, *argv)
        assert code == codes.OK, err
        settings = json.loads(out)["job"]["settings"]
        assert (settings["level"], settings["rank"]) == ("priority", 3 if extra else 0)
    found = jobs()
    assert ids(queue_store.walk_order(found, levels_read.Reader(rounds).place(found))) \
        == ["p3", "p0", "plain"]
    shown = queue.show("p3")
    assert "  level: priority, rank 3 (from the add; not tied to a build)" in shown.lines
    assert not any(line.startswith("  settings:") and "priority" in line
                   for line in shown.lines)


@pytest.mark.parametrize(("argv", "code", "problem", "hint", "exit_code"), [
    (("--level", "hotfix"), "no-such-level", "rounds configures no level named 'hotfix'",
     "give one of: critical (runs through CI by itself, first; every other batch waits); "
     "priority (first in the builder queue, the check line and the lander, batched as "
     "usual); normal (the back of the line); low (behind every normal build, even ones "
     "added later); parked (sits in every line; never builds, lands or launches until "
     "released)", codes.USAGE),
    (("--level", "parked"), "level-never", "parked is a level of a build",
     "add the job with --round ROUND --stage B<n> --step STEP, or hold it with moxi "
     "launcher queue hold JOB", codes.REFUSED),
    (("--level", "critical"), "level-asks",
     "critical asks the operator first, so a job takes it only through its build",
     "add the job with --round ROUND --stage B<n> --step STEP, and the build is marked "
     "instead: moxi rounds mark ROUND B<n> --level critical --reason TEXT, which puts the "
     "question", codes.REFUSED),
    (("--level", "priority", "--rank", "100"), "bad-rank", "--rank is 100",
     "give a whole number from -99 to 99", codes.USAGE),
    (("--level", "priority", "--rank", "-100"), "bad-rank", "--rank is -100",
     "give a whole number from -99 to 99", codes.USAGE),
    (("--rank", "2"), "rank-without-level",
     "--rank orders a job within its level, and the job has none",
     "give --level LEVEL beside --rank", codes.USAGE),
    (("--level", "priority", "--round", ROUND, "--stage", "B2", "--step", "fix"),
     "level-of-build", "a build's job takes the build's level",
     "leave out --level and --rank", codes.USAGE),
    (("--rank", "1", "--round", ROUND, "--stage", "B2", "--step", "fix"),
     "level-of-build", "a build's job takes the build's level",
     "leave out --level and --rank", codes.USAGE),
])
def test_each_level_refusal_says_its_line_and_writes_nothing(
        rounds, brief, tmp_path, capsys, argv, code, problem, hint, exit_code):
    code_got, _, err = cli_run(capsys, "add", "--brief-file", str(brief), "--id", "j",
                               "--harness", "claude", *argv)
    assert code_got == exit_code
    assert f"{problem} [{code}]" in err
    assert f"hint: {hint}" in err
    assert "rounds level" not in err
    assert jobs() == []


def test_level_needs_rounds_with_its_levels(monkeypatch, brief, tmp_path, capsys):
    monkeypatch.setattr(round_step, "rounds_api", lambda: None)
    code, _, err = cli_run(capsys, "add", "--brief-file", str(brief), "--id", "j",
                           "--level", "priority")
    assert code == codes.REFUSED
    assert "[level-needs-rounds]" in err
    assert jobs() == []


def test_levels_renamed_in_the_config_behave_by_what_they_declare(
        rounds, brief, tmp_path, capsys):
    rounds.configured = RENAMED
    make("plain")
    add_cli(capsys, brief, "--id", "later-job", "--level", "later")
    add_cli(capsys, brief, "--id", "rush-job", "--level", "rush")
    for name, code in (("shelf", "level-never"), ("ask-me", "level-asks"),
                       ("normal", "no-such-level")):
        got, _, err = cli_run(capsys, "add", "--brief-file", str(brief), "--id", "x",
                              "--level", name)
        assert got != codes.OK and f"[{code}]" in err
        assert name in err
    make("tied", tie=(ROUND, "B1"))
    make("shelved", tie=(ROUND, "B2"))
    rounds.answers[(ROUND, "B1")] = at_level("rush", levels=RENAMED)
    rounds.answers[(ROUND, "B2")] = at_level("shelf", levels=RENAMED)
    found = jobs()
    placed = levels_read.Reader(rounds).place(found)
    assert ids(queue_store.walk_order(found, placed)) == [
        "rush-job", "tied", "plain", "later-job", "shelved"]
    assert [job.job_id for job in found if not placed[job.seq].walks] == ["shelved"]


# -- --again -------------------------------------------------------------------------------


def test_again_keeps_the_tie_level_rank_and_urgent_and_a_new_tie_drops_the_level(
        rounds, brief, tmp_path, capsys):
    tied = queue.add(queue.Asked(brief_file=str(brief), caller_cwd=str(tmp_path),
                                 job_id="tied", round=ROUND, stage="B2", step="fix",
                                 harness="claude", urgent=True))
    own = add_cli(capsys, brief, "--id", "own", "--level", "priority", "--rank", "4",
                  "--urgent")
    for job_id in ("tied", "own"):
        queue.remove(job_id)
    copy = add_cli(capsys, brief, "--again", "tied", "--id", "tied-2")["job"]["settings"]
    assert copy[round_step.ROUND_STEP] == tied.data["job"]["settings"][
        round_step.ROUND_STEP]
    assert copy["urgent"] is True and "level" not in copy
    copy = add_cli(capsys, brief, "--again", "own", "--id", "own-2")["job"]["settings"]
    assert (copy["level"], copy["rank"], copy["urgent"]) == ("priority", 4, True)
    reranked = add_cli(capsys, brief, "--again", "own", "--id", "own-3", "--rank",
                       "-2")["job"]["settings"]
    assert (reranked["level"], reranked["rank"]) == ("priority", -2)
    tied_copy = add_cli(capsys, brief, "--again", "own", "--id", "own-4", "--round",
                        ROUND, "--stage", "B3", "--step", "fix")["job"]["settings"]
    assert "level" not in tied_copy and "rank" not in tied_copy
    assert tied_copy["urgent"] is True
    assert own["job"]["settings"]["level"] == "priority"


def test_a_replaced_job_keeps_its_tie_level_rank_urgent_mark_and_place(
        rounds, brief, tmp_path, capsys):
    rounds.answers[(ROUND, "B2")] = at_level("priority", 7)
    make("plain")
    queue.add(queue.Asked(brief_file=str(brief), caller_cwd=str(tmp_path), job_id="tied",
                          round=ROUND, stage="B2", step="fix", harness="claude",
                          urgent=True))
    add_cli(capsys, brief, "--id", "own", "--level", "priority", "--rank", "4", "--urgent")
    before = {job_id: find(job_id) for job_id in ("tied", "own")}
    new = tmp_path / "new.md"
    new.write_text("Do the other work.\n")
    for place, job_id in enumerate(("tied", "own"), start=1):
        code, out, err = cli_run(capsys, "replace", job_id, "--brief-file", str(new))
        assert code == codes.OK, err
        assert out.startswith(f"replaced {job_id}: kept place {place}, ")
        now = find(job_id)
        assert now.brief == "Do the other work.\n"
        assert now.settings == before[job_id].settings
        assert now.urgent
    assert levels_read.tie(find("tied")) == (ROUND, "B2")
    assert levels_read.own_level(find("own").settings) == ("priority", 4)
    assert [row["job_id"] for row in tick.listing().data["waiting"]] == [
        "tied", "own", "plain"]


def test_a_replaced_job_the_walk_passes_over_says_why_it_has_no_place(
        rounds, brief, capsys):
    make("sitting", tie=(ROUND, "B4"))
    rounds.answers[(ROUND, "B4")] = at_level("parked")
    code, out, _ = cli_run(capsys, "replace", "sitting", "--brief-file", str(brief))
    assert code == codes.OK
    assert out.startswith("replaced sitting: no place (p/r B4 is at level parked), ")
    rounds.broken[ROUND] = Unreadable("its log can't be read")
    code, out, _ = cli_run(capsys, "replace", "sitting", "--brief-file", str(brief),
                           "--json")
    assert code == codes.OK
    assert json.loads(out)["position"] is None


def test_a_stored_level_gone_or_now_never_walks_plain_and_show_says_why(
        rounds, brief, tmp_path):
    make("gone", level="hotfix", rank=5)
    make("now-never", level="low", rank=2)
    make("now-asks", level="priority", rank=1)
    make("plain")
    configured = [dict(one) for one in SHIPPED]
    configured[3]["runs"] = "never"
    configured[1]["asks"] = True
    rounds.configured = configured
    found = jobs()
    assert ids(queue_store.walk_order(found, levels_read.Reader(rounds).place(found))) \
        == ["now-asks", "gone", "now-never", "plain"]
    assert ("  level: normal, rank 0 (from the add; not tied to a build; hotfix is no "
            "longer configured)") in queue.show("gone").lines
    assert ("  level: normal, rank 0 (from the add; not tied to a build; low no longer "
            "takes jobs)") in queue.show("now-never").lines


# -- without rounds ------------------------------------------------------------------------


def test_without_rounds_or_with_an_older_one_the_walk_is_todays_and_level_refused(
        monkeypatch, step_dir, brief, tmp_path, capsys):
    from moxi import modules

    mixed_set()
    expected = ids(todays_walk(jobs()))
    older = LevelRounds(step_dir)
    older.answers[(ROUND, "B1")] = at_level("critical")
    monkeypatch.setattr(round_step, "rounds_api", lambda: older)
    loading = modules.load

    def load(name, *, interface=None):
        if name == "rounds" and interface == levels_read.LEVELS_INTERFACE:
            return type("Found", (), {"ok": False, "api": None})()
        return loading(name, interface=interface)

    monkeypatch.setattr(modules, "load", load)
    for api in (None, older):
        monkeypatch.setattr(round_step, "rounds_api", lambda api=api: api)
        assert levels_read.installed_api() is None
        listed = tick.listing().data["waiting"]
        assert [row["job_id"] for row in listed if row["position"] is not None] == expected
        code, _, err = cli_run(capsys, "add", "--brief-file", str(brief), "--id", "x",
                               "--level", "priority")
        assert code == codes.REFUSED and "[level-needs-rounds]" in err
    assert older.calls == []


def test_a_tick_given_rounds_without_the_level_calls_walks_as_today(step_dir):
    write_rotation(("a1", "claude", 1))
    make("plain")
    make("tied", tie=(ROUND, "B1"))
    run_tick(Rounds(step_dir))
    assert find("plain").state in ("launching", "running")


# -- through the real rounds ---------------------------------------------------------------


def test_the_level_rounds_records_for_a_build_is_the_one_the_queue_walks_by(
        tmp_path, monkeypatch):
    from moxi import cli as core_cli

    monkeypatch.setattr(share, "installed_for_paths",
                        lambda: lambda paths: dict.fromkeys(paths, "proj-a"))

    root = tmp_path / "roots" / "proj-a"
    root.mkdir(parents=True)
    notes = tmp_path / "notes"
    notes.mkdir()
    assert core_cli.main(["projects", "add", "proj-a", "--root", str(root)]) == 0
    assert core_cli.main(["projects", "set", "proj-a", "--notes-root", str(notes)]) == 0
    name = "proj-a/a-round"
    assert core_cli.main(["rounds", "open", name, "--description", "a placeholder round",
                          "--flow", "fix", "--as", "planner"]) == 0
    path = notes / "rounds" / "a-round" / "round.jsonl"
    written = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    events = []
    for stage in ("B1", "B2"):
        branch = {"repo": "proj-a", "branch": f"branch-{stage.lower()}"}
        events.append(("planner", {"type": "stage.declared", "id": stage, **branch}))
        events.append(("lead", {"type": "build.commissioned", "stage": stage, **branch,
                                "base": "0" * 40, "target": "main", "builder": "builder-1",
                                "build": "0123456789abcdef", "worktree": "/w/" + stage}))
    events.append(("lead", {"type": "build.level", "stage": "B2", "kind": "ruled",
                            "level": "priority",
                            "as_set": {"runs": "batched", "lands_while_paused": False,
                                       "side": "before"},
                            "rank": 3, "reason": "it unblocks B3", "by": "lead"}))
    with path.open("a", encoding="utf-8") as fh:
        for n, (actor, fields) in enumerate(events, start=len(written) + 1):
            fh.write(json.dumps({"v": written[0]["v"], "n": n, "at": "2026-01-01T00:00:00Z",
                                 "actor": actor, **fields}) + "\n")
    make("plain")
    make("b1", tie=(name, "B1"))
    make("b2", tie=(name, "B2"))
    api = levels_read.installed_api()
    assert api is not None
    placed = levels_read.Reader(api).place(jobs())
    assert [(placed[job.seq].level, placed[job.seq].rank) for job in jobs()] == [
        (None, 0), ("normal", 0), ("priority", 3)]
    assert ids(queue_store.walk_order(jobs(), placed)) == ["b2", "plain", "b1"]
    assert [row["level"] for row in tick.listing().data["waiting"]] == [
        "priority", None, "normal"]
