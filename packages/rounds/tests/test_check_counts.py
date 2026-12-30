"""What a green of the project's whole check counts for: what a run's record says of its
place and of the words it was declared with, and the one rule every reader of the check
goes by."""

from __future__ import annotations

import json
import shlex
from pathlib import Path

import pytest
from test_queue_join import no_lander_process, repo, round_log, verify  # noqa: F401 -- fixtures

from moxi_rounds import (api, checking, cloud_check, commissioning, finish_gates, joining,
                         log, numbers, showing, steps)
from moxi_rounds import settings as own
from moxi_rounds import state as states
from moxi_rounds.errors import Refused

ROUND = "proj-a/a-round"
SCOPED = "make scoped -j{workers} --base {base}"
FULL = "make full -j{workers} {root}"
LANE = 'command = "make far"\nworkers = 4'


# -- what a record says ------------------------------------------------------------------

@pytest.mark.parametrize("run, place", [
    ({}, "here"),
    ({"by": "cloud"}, "cloud"),
    ({"by": "ci"}, "ci"),
    ({"lane": "far"}, "far"),
    ({"place": "far", "lane": "far"}, "far"),
    ({"place": "here"}, "here"),
])
def test_a_record_without_a_place_is_read_by_its_lane_and_who_ran_it(run, place):
    assert checking.place_of(run) == place


def test_the_words_as_written_keep_every_placeholder_and_figure(write_config):
    def words(land: str, *, full: bool = False) -> list[str] | None:
        write_config(f'[projects.proj-a]\nland = "{land}"\ncheck = {{ '
                     'command = "make {root} -j{workers}", scoped = "make {base}", '
                     'workers = 3 }\n')
        return checking.as_written(own.load(), "proj-a", full=full)

    assert words("queue") == ["make", "{base}"]
    assert words("queue", full=True) == ["make", "{root}", "-j{workers}"]
    assert words("finish") == ["make", "{root}", "-j{workers}"]
    write_config("[projects.proj-a]\n")
    assert checking.as_written(own.load(), "proj-a") is None


# -- the one rule, through every reader --------------------------------------------------

@pytest.fixture
def configure(write_config):
    """The project's settings: who checks (`by`), the check's words and figures, and what
    its lane `far` runs (none with `lane` None)."""

    def write(by: str = "local", *, land: str = "queue", scoped: str = SCOPED,
              command: str = FULL, workers: int = 2, lane: str | None = LANE) -> None:
        write_config(
            f"[projects.proj-a]\nland = {json.dumps(land)}\n"
            f"check_by = {json.dumps(by)}\n"
            f"check = {{ command = {json.dumps(command)}, scoped = {json.dumps(scoped)}, "
            f"workers = {workers} }}\n"
            + ("" if lane is None else f"[projects.proj-a.lanes.far]\n{lane}\n"))

    write()
    return write


class Built:
    """B1 commissioned on `work`, one commit made on it and verified at its tip, with the
    records of its whole checks written by hand, as a check anywhere writes them."""

    def __init__(self, path: Path, repo):  # noqa: F811 -- repo is a fixture
        self.path, self.repo = path, repo
        log.append(path, "stage.declared", {"id": "B1", "repo": "proj-a",
                                            "branch": "work", "after": []}, by="planner")
        made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
        self.tree = type(repo)(made.worktree)
        self.tree.commit("work.txt", "the work")
        verify(path, "B1", self.tree.rev())

    def ran(self, exit_code: int | None = 0, **fields) -> dict:
        return log.append(self.path, "check.ran", {
            "stage": "B1", "step": "check", "commit": self.tree.rev(),
            "merge_base": self.repo.rev("main"), "exit_code": exit_code, **fields},
            by="coder")

    def here(self, exit_code: int | None = 0, *, full: bool = False, old: bool = False,
             **fields) -> dict:
        """A run on this machine under the settings `configure()` writes; with `old`, one
        recorded before a run named its place and its words."""
        argv = (["make", "full", "-j2", str(self.repo.root)] if full else
                ["make", "scoped", "-j2", "--base", self.repo.rev("main")])
        named = {} if old else {"place": "here",
                                "declared": (FULL if full else SCOPED).split()}
        return self.ran(exit_code, argv=checking.recorded_argv(argv), output="check-1.log",
                        duration_s=1.0, **named, **fields)

    def lane(self, exit_code: int | None = 0, *, old: bool = False) -> dict:
        return self.ran(exit_code, argv=["make", "far"], output="check-1.log",
                        duration_s=1.0, lane="far", lane_host="a-host",
                        **({} if old else {"place": "far"}))

    def cloud(self, exit_code: int = 0, *, old: bool = False) -> dict:
        return self.ran(exit_code, by="cloud", branch="cloud/b1", result_commit="a" * 40,
                        result_exit=exit_code, packages={"a": "passed"}, failed_ids=[],
                        flaky=[], environment_failures=[],
                        **({} if old else {"place": "cloud"}))

    def cut_in_the_cloud(self) -> None:
        asked = {"stage": "B1", "commit": self.tree.rev(),
                 "merge_base": self.repo.rev("main"), "branch": "cloud/b1-r2"}
        log.append(self.path, cloud_check.REQUESTED, asked, by="coder")
        log.append(self.path, cloud_check.UNFINISHED_EVENT, {
            **asked, "result_commit": "b" * 40, "result_exit": 124,
            "why": "the check exited 124"}, by="coder")

    @property
    def state(self) -> states.State:
        return states.fold(log.read_round(self.path))

    def step(self) -> steps.Step:
        seen = checking.seen_of(self.state, ROUND, settings=own.load())
        return steps.one(self.state, "check", "B1", name=ROUND, seen=seen)

    def gates(self) -> list[int]:
        seen = checking.seen_of(self.state, ROUND, settings=own.load())["B1"]
        return [one.number for one in finish_gates.unmet(self.state, "B1", seen=seen,
                                                         name=ROUND)]

    def joins(self) -> bool:
        try:
            return joining.join(ROUND, "B1", by="coder").tip == self.tree.rev()
        except Refused as exc:
            assert ["the check of B1 has not passed" in one.reason
                    for one in exc.unmet] == [True]
            return False

    def shown(self) -> dict:
        [build] = showing.data(showing.show(ROUND, refresh=False))["builds"]
        return build["check"]

    def met(self) -> dict[str, bool]:
        """Whether each reader that reads the settings takes the check as met."""
        return {"step": self.step().state == steps.DONE,
                "finish": finish_gates.CHECKED not in self.gates(),
                "join": self.joins(),
                "due": api.check_due(ROUND, "B1")["reason"] == "check-passed-at-tip"}

    def logged(self) -> bool:
        """Whether the count of time, which reads the log alone, takes it as met."""
        return steps.one(self.state, "check", "B1", name=ROUND,
                         seen=numbers.logged(self.state)).state == steps.DONE


#: What `Built.met` gives where every reader takes the check as met, and where none does.
MET = dict.fromkeys(("step", "finish", "join", "due"), True)
NOT_MET = dict.fromkeys(MET, False)


@pytest.fixture
def built(repo, round_log) -> Built:  # noqa: F811 -- fixtures
    return Built(round_log, repo)


BY = pytest.mark.parametrize("by", ["local", "cloud"])
OLD = pytest.mark.parametrize("old", [False, True], ids=["now", "old-record"])


@BY
@OLD
@pytest.mark.parametrize("kind", ["here", "lane", "cloud"])
def test_a_green_from_any_place_meets_every_reader_and_a_red_none(built, configure, by,
                                                                  old, kind):
    configure(by)

    getattr(built, kind)(0, old=old)
    assert built.met() == MET and built.logged()
    assert built.shown()["exit_code"] == 0

    getattr(built, kind)(1, old=old)
    assert built.met() == NOT_MET and not built.logged()
    assert built.shown()["exit_code"] == 1
    assert api.check_due(ROUND, "B1")["reason"] == "check-failed-at-tip"


@BY
@pytest.mark.parametrize("first, then", [("cloud", "here"), ("here", "cloud"),
                                         ("lane", "here"), ("here", "lane"),
                                         ("cloud", "lane"), ("lane", "cloud")])
def test_the_newest_whole_check_at_the_tip_decides_wherever_it_ran(built, configure, by,
                                                                   first, then):
    configure(by)
    getattr(built, first)(0)
    getattr(built, then)(1)
    assert built.met() == NOT_MET and not built.logged()
    assert built.step().owes or by == "local"

    getattr(built, first)(0)
    assert built.met() == MET and built.logged()


@BY
def test_a_later_red_here_is_what_the_step_says_it_owes(built, configure, by):
    configure(by)
    built.cloud(0)
    built.here(1)

    [checked] = [one.unmet.reason for one in finish_gates.unmet(
        built.state, "B1", name=ROUND,
        seen=checking.seen_of(built.state, ROUND, settings=own.load())["B1"])]

    tip = built.tree.rev()[:12]
    assert checked.startswith(f"the check of B1 has not passed at {tip}")
    if by == "cloud":
        assert f"the newest run of check for B1, at {tip}, exited 1" in checked


CUTS = [{"exit_code": None}, {"exit_code": -9}, {"exit_code": 75},
        {"exit_code": 1, "cap_end": "memory"}, {"exit_code": 137, "cap_end": "waiter-gone"}]


@BY
@pytest.mark.parametrize("cut", CUTS, ids=["time", "signal", "try-again", "memory",
                                           "waiter-gone"])
def test_a_cut_is_no_green_and_hides_neither_a_green_nor_a_red(built, configure, by, cut):
    configure(by)
    built.here(**cut)
    assert built.met() == NOT_MET and not built.logged()

    built.here(0)
    built.here(**cut)
    built.cut_in_the_cloud()
    assert built.met() == MET and built.logged()
    assert built.shown()["exit_code"] == 0

    built.cloud(1)
    built.here(**cut)
    built.cut_in_the_cloud()
    assert built.met() == NOT_MET and not built.logged()
    assert built.shown()["exit_code"] == 1


def test_a_run_that_ended_for_memory_with_exit_0_is_a_green(built):
    built.here(0, cap_end="memory")
    assert built.met() == MET


@BY
@pytest.mark.parametrize("change, here, lane, cloud", [
    ({"workers": 8}, True, True, True),
    ({"lane": 'command = "make far --again"\nworkers = 9\nmemory_mib = 512\n'
              'timeout_s = 5'}, True, True, True),
    ({"lane": None}, True, True, True),
    ({"scoped": "make other --base {base}"}, False, True, True),
    ({"command": "make everything"}, True, True, True),
], ids=["figures", "lane-words", "lane-removed", "scoped", "command"])
def test_what_a_scoped_green_outlives(built, configure, by, change, here, lane, cloud):
    for kind, counts in (("here", here), ("lane", lane), ("cloud", cloud)):
        configure(by)
        getattr(built, kind)(0)
        assert built.met() == MET
        configure(by, **change)
        assert (kind, built.met()) == (kind, MET if counts else NOT_MET)


def test_a_scoped_green_here_outlives_a_change_of_the_scopes_memory_figures(
        built, write_config):
    scoped = "make scoped HIGH={memory_high_mib} MAX={memory_max_mib} --base {base}"

    def configure(high: int, most: int, *, words: str = scoped) -> None:
        write_config(
            '[projects.proj-a]\nland = "queue"\n'
            f'check = {{ command = "make full", scoped = {json.dumps(words)}, '
            f"memory_high_mib = {high}, memory_max_mib = {most} }}\n")

    configure(9216, 10752)
    assert checking.scoped(own.load(), "proj-a") == [
        "make", "scoped", "HIGH=9216", "MAX=10752", "--base", "{base}"]
    assert checking.as_written(own.load(), "proj-a") == scoped.split()
    built.ran(0, argv=["make", "scoped", "HIGH=9216", "MAX=10752", "--base", "b"],
              output="check-1.log", duration_s=1.0, place="here",
              declared=scoped.split())
    assert built.met() == MET

    configure(12288, 14336)
    assert checking.scoped(own.load(), "proj-a")[2:4] == ["HIGH=12288", "MAX=14336"]
    assert built.met() == MET

    configure(12288, 14336, words="make scoped HIGH=12288 MAX=14336 --base {base}")
    assert built.met() == NOT_MET


def test_a_lanes_words_take_the_scopes_memory_figures_from_the_check(write_config):
    write_config(
        '[projects.proj-a]\nland = "queue"\n'
        'check = { command = "make full {memory_max_mib}", '
        'scoped = "make scoped {memory_high_mib} {workers}", workers = 2, '
        "memory_high_mib = 512, memory_max_mib = 1024 }\n"
        '[projects.proj-a.lanes.far]\nworkers = 4\n')
    read = own.load()

    assert checking.lane_words(read, "proj-a", "far", "scoped") == [
        "make", "scoped", "512", "4"]
    assert checking.declared(read, "proj-a") == ["make", "full", "1024"]


@pytest.mark.parametrize("change, counts", [({"command": "make everything"}, False),
                                            ({"scoped": "make other"}, True),
                                            ({"workers": 8}, True)])
def test_a_full_green_here_is_compared_with_the_full_command(built, configure, change,
                                                             counts):
    built.here(0, full=True)
    assert built.met() == MET
    configure(**change)
    assert built.met() == (MET if counts else NOT_MET)


@pytest.mark.parametrize("before, after", [("cloud", "local"), ("local", "cloud")])
@pytest.mark.parametrize("kind", ["here", "lane", "cloud"])
def test_a_green_outlives_a_change_of_who_checks(built, configure, before, after, kind):
    configure(before)
    getattr(built, kind)(0)
    configure(after)
    assert built.met() == MET


def test_a_green_here_by_another_command_leaves_the_check_due(built, configure):
    built.here(0)
    configure(scoped="make other --base {base}")

    found = api.check_due(ROUND, "B1")

    assert (found["due"], found["reason"], found["run"]) == (True, None, None)
    why = checking.why_not(built.state, "B1", "check", tip=built.tree.rev(), argv=(),
                           declared=checking.declared_now(own.load(), "proj-a"))
    assert f"but its command was {shlex.join(SCOPED.split())}, and" in why
    assert "is now make other --base" in why


def test_a_check_only_if_due_runs_after_a_green_here_by_another_command(built, configure):
    built.here(0)
    configure(scoped="git rev-parse {base}", lane=None)

    done = checking.check(ROUND, "B1", by="coder", if_due=True)
    again = checking.check(ROUND, "B1", by="coder", if_due=True)

    assert isinstance(done, checking.Ran) and done.passed
    assert isinstance(again, checking.NotRun) and again.exit_code == 0
    assert again.run["declared"] == ["git", "rev-parse", "{base}"]


@pytest.mark.parametrize("ran, yields_to", [
    (("here",), 0),
    (("lane",), 0),
    (("cloud",), 0),
    (("old",), 0),
    (("red",), 0),
    (("lane", "red"), 1),
    (("red", "lane"), 1),
    (("lane", "cut"), 0),
    (("red", "cut"), 0),
    (("cut", "cut"), 1),
])
@pytest.mark.parametrize("changed", [None, "command", "workers", "undeclared"])
def test_a_check_only_if_due_yields_to_the_run_that_decides(built, configure, write_config,
                                                            ran, changed, yields_to):
    make = {"here": lambda: built.here(0), "old": lambda: built.here(0, old=True),
            "red": lambda: built.here(1), "cut": lambda: built.here(None),
            "lane": lambda: built.lane(0), "cloud": lambda: built.cloud(0)}
    made = [make[one]() for one in ran]
    if changed == "command":
        configure(scoped="make other --base {base}")
    elif changed == "workers":
        configure(workers=8)
    elif changed == "undeclared":
        write_config("[projects.proj-a]\n")

    found = checking._checked_already(built.state, "B1", "check", name=ROUND,
                                      tip=built.tree.rev(), settings=own.load())

    # A record that names no words is compared by its argv, which the workers are part of.
    if (changed, *ran) in {("command", "here"), ("command", "old"), ("workers", "old")}:
        assert found is None
    else:
        assert found.run["n"] == made[yields_to]["n"]
    assert (found is None) == api.check_due(ROUND, "B1")["due"]


@pytest.mark.parametrize("full", [False, True])
def test_an_old_record_here_is_compared_by_its_argv(built, configure, full):
    built.here(0, full=full, old=True)
    assert built.met() == MET
    configure(workers=8)
    assert built.met() == NOT_MET


def test_a_new_commit_ends_every_green_and_the_old_tip_keeps_its_own(built):
    built.here(0)
    before = built.tree.rev()
    built.tree.commit("more.txt", "more work")
    verify(built.path, "B1", built.tree.rev())
    assert built.met() == NOT_MET
    built.lane(1)
    assert built.met() == NOT_MET

    built.tree.git("reset", "-q", "--hard", before)
    assert built.step().state == steps.DONE
    assert api.check_due(ROUND, "B1")["reason"] == "check-passed-at-tip"


def test_a_project_with_no_queue_goes_by_the_same_rule(built, configure):
    configure(land="finish")

    def met() -> tuple[bool, bool, str | None]:
        return (built.step().state == steps.DONE,
                finish_gates.CHECKED not in built.gates(),
                api.check_due(ROUND, "B1")["reason"])

    passed = (True, True, "check-passed-at-tip")
    built.here(0)  # its scoped command is not read there
    assert met() == (False, False, None)
    built.here(0, full=True)
    assert met() == passed
    configure(land="finish", workers=8, scoped="make other")
    assert met() == passed
    configure(land="finish", command="make everything")
    assert met() == (False, False, None)
    built.lane(0)
    configure(land="finish", command="make everything", lane=None)
    assert met() == passed
    built.here(1, full=True)
    assert met() == (False, False, "check-failed-at-tip")
