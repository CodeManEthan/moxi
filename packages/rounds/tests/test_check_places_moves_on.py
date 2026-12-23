"""What a check does with a place that started it and gave no result, in a project that
names its check places: the record it leaves, and where the check goes then. The lanes are
stand-ins, and one script plays the check at every place, by a plan for each."""

from __future__ import annotations

import json
import shlex
import sys
from pathlib import Path

import pytest
from quiet_kit import update  # noqa: F401 -- a fixture
from test_check import PY, ROUND, build, ran, repo  # noqa: F401 -- fixtures
from test_check_choice import Places
from test_check_driver import check
from test_lane_check import GONE

from moxi_rounds import check_line, checking, cloud_check, log, quiet
from moxi_rounds.cli import main
from moxi_rounds.errors import Refused

#: The check: it does what the next line of its place's plan says, and passes with none.
SCRIPT = """
import json, os, pathlib, signal, sys, time
plans, homes = pathlib.Path(sys.argv[1]), json.loads(sys.argv[2])
cwd = pathlib.Path(os.path.realpath(os.getcwd()))
place = next((place for place, home in homes.items()
              if pathlib.Path(os.path.realpath(home)) in cwd.parents), "here")
plan = plans / f"{place}.txt"
lines = plan.read_text(encoding="utf-8").split() if plan.exists() else []
plan.write_text("\\n".join(lines[1:]), encoding="utf-8")
with open(plans / "runs.txt", "a", encoding="utf-8") as runs:
    runs.write(place + "\\n")
act = lines[0] if lines else "0"
if act == "killed":
    os.kill(os.getpid(), signal.SIGKILL)
if act == "hangs":
    time.sleep(60)
sys.exit(int(act))
"""
POSIX_SIGNAL = pytest.mark.skipif(sys.platform == "win32", reason="Windows shows no signal "
                                  "in an exit code, so there such a run reads as red")
#: What a run does, the cause it is recorded with and the words that say why.
CUTS = [pytest.param("hangs", cloud_check.TIME, "time limit", id="time"),
        pytest.param("75", cloud_check.COMMAND, "exited 75", id="command"),
        pytest.param("killed", cloud_check.KILLED, "signal 9", id="killed",
                     marks=POSIX_SIGNAL)]


class Ends(Places):
    """`Places` whose check plays, at each place, the plan `plays` gives it."""

    def __init__(self, write_config, tmp_path: Path, log_path: Path):
        super().__init__(write_config, tmp_path)
        self.path = log_path
        self.plans = tmp_path / "plans"
        self.plans.mkdir()
        self.play = tmp_path / "plays.py"
        self.play.write_text(SCRIPT, encoding="utf-8")

    def set(self, places: str | None, *, first: str = "", second: str = "",
            more: str = "", timeout_s: float = 60) -> None:
        assert self.first.table and self.second.table
        homes = {"first": str(self.first.home), "second": str(self.second.home)}
        words = shlex.join([PY, str(self.play), str(self.plans), json.dumps(homes)])
        self.write_config(
            f"[projects.proj-a]\n"
            f"check = {{ command = {json.dumps(words)}, timeout_s = {timeout_s} }}\n"
            + ("" if places is None else f"check_places = {places}\n") + more
            + f"[projects.proj-a.lanes.first]\n{first}\n"
              f"[projects.proj-a.lanes.second]\n{second}\n")

    def plays(self, **acts: str) -> None:
        """What each place's next runs do, in words: an exit code, `hangs` or `killed`."""
        for place, found in acts.items():
            (self.plans / f"{place}.txt").write_text(found, encoding="utf-8")

    @property
    def runs(self) -> list[str]:
        """The place of each run the script made, in order."""
        found = self.plans / "runs.txt"
        return found.read_text(encoding="utf-8").split() if found.exists() else []

    @property
    def cuts(self) -> list[dict]:
        return [one for one in log.read(self.path)
                if one["type"] == cloud_check.UNFINISHED_EVENT]


@pytest.fixture
def ends(build, write_config, tmp_path, fenced, monkeypatch):  # noqa: F811
    monkeypatch.setattr(checking, "LANE_POLL_S", 0.1)
    return Ends(write_config, tmp_path, build[0])


def nothing_held() -> bool:
    lock_path = checking.lock_file()
    return (check_line.records(lock_path) == [] and check_line.lane_owners(lock_path) == {}
            and quiet.live_tickets() == [])


# -- how a run ended -----------------------------------------------------------------------

@pytest.mark.parametrize("code, cap_end, cause", [
    (0, None, None), (0, "memory", None), (1, None, None), (3, None, None),
    (1, "memory", "memory"), (None, "memory", "memory"), (-9, "memory", "memory"),
    (75, "memory", "memory"), (None, None, "time"), (-15, None, "killed"),
    (75, None, "command")])
def test_the_first_row_that_fits_says_how_a_run_ended(code, cap_end, cause):
    cap = {} if cap_end is None else {"cap_mib": 128, "cap_end": cap_end}
    found = checking.cut_of(code, cap, 2.0)
    assert (None if found is None else found[0]) == cause
    if cap_end is not None and cause is not None:
        assert "128 MiB" in found[1]


@pytest.mark.parametrize("named", [{"local": True}, {"lane": "first"}],
                         ids=["here", "lane"])
@pytest.mark.parametrize("act, cause, words", CUTS)
def test_a_cut_at_a_place_named_by_hand_is_recorded_and_ends_the_check(
        ends, named, act, cause, words):
    ends.set('["second", "here"]', timeout_s=3 if act == "hangs" else 60)
    place = named.get("lane", "here")
    ends.plays(**{place: act})
    found = check(**named)
    assert isinstance(found, checking.Cut) and not found.passed and found.exit_code == 1
    [cut] = ends.cuts
    assert (cut["place"], cut["cause"], cut["branch"], cut["result_commit"],
            cut["result_exit"]) == (place, cause, None, None, None)
    assert words in cut["why"] and "full" not in cut
    assert found.output.is_file() and found.event == cut
    assert ran(ends.path) == [] and ends.runs == [place] and nothing_held()


@pytest.mark.parametrize("named", [{"local": True}, {"lane": "first"}],
                         ids=["here", "lane"])
@pytest.mark.parametrize("code", [0, 1, 74])
def test_a_run_that_ends_by_itself_is_a_result(ends, named, code):
    ends.set('["here"]')
    ends.plays(**{named.get("lane", "here"): str(code)})
    assert check(**named).exit_code == code
    assert [one["exit_code"] for one in ran(ends.path)] == [code] and ends.cuts == []


def test_a_named_lane_lost_mid_run_is_recorded(ends):
    ends.first.ssh = [PY, "-c", GONE]
    ends.set('["here"]')
    found = check(lane="first")
    [cut] = ends.cuts
    assert (cut["place"], cut["cause"]) == ("first", cloud_check.LOST)
    assert "was lost mid-run" in cut["why"] and found.exit_code == 1
    assert ran(ends.path) == [] and nothing_held()


def test_the_full_check_marks_its_cut(ends):
    ends.set('["here"]')
    ends.plays(here="75")
    check(full=True, urgent=True)
    assert [one["full"] for one in ends.cuts] == [True]


def test_the_command_says_the_place_and_the_cause_and_exits_1(ends, capsys):
    ends.set('["here"]')
    ends.plays(here="75")
    assert main(["check", ROUND, "B1", "--local"]) == 1
    said = capsys.readouterr().out
    assert "on this machine: no result (command)" in said and "output: " in said


def test_a_cut_is_not_recorded_for_a_build_that_moved_meanwhile(ends, build, monkeypatch):  # noqa: F811
    ends.set('["here"]')
    ends.plays(here="75")
    run_held = checking.run_held

    def moves(*args, **options):
        done = run_held(*args, **options)
        build[1].commit("more.txt", "more work")
        return done

    monkeypatch.setattr(checking, "run_held", moves)
    with pytest.raises(Refused):
        check(local=True)
    assert ends.cuts == [] and ran(ends.path) == [] and nothing_held()


@pytest.mark.parametrize("act, code", [("hangs", None), ("75", 75)])
def test_with_no_list_a_cut_run_is_recorded_as_before(ends, act, code):
    ends.set(None, timeout_s=3 if act == "hangs" else 60)
    ends.plays(here=act)
    found = check(urgent=True)
    assert isinstance(found, checking.Ran) and found.exit_code == code
    assert [one["exit_code"] for one in ran(ends.path)] == [code] and ends.cuts == []


def test_with_no_list_a_lost_lane_records_nothing(ends):
    ends.first.ssh = [PY, "-c", GONE]
    ends.set(None)
    with pytest.raises(Refused, match="was lost mid-run"):
        check(lane="first")
    assert ends.cuts == [] and ran(ends.path) == []
