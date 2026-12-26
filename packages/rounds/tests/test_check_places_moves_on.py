"""What a check does with a place that started it and gave no result, in a project that
names its check places: the record it leaves, and where the check goes then. The lanes are
stand-ins, and one script plays the check at every place, by a plan for each."""

from __future__ import annotations

import json
import shlex
import subprocess
import sys
from pathlib import Path

import pytest
from quiet_kit import is_free, update  # noqa: F401 -- a fixture
from test_check import PY, ROUND, build, ran, repo  # noqa: F401 -- fixtures
from test_check_choice import NOT_READY, Places
from test_check_driver import build_lock, check, count  # noqa: F401 -- a fixture
from test_check_parked import set_level
from test_lane_check import GONE
from test_quiet_places import met

from moxi_rounds import (
    check_driver,
    check_line,
    check_places,
    checking,
    cloud_check,
    log,
    precheck_owed,
    quiet,
    sending,
)
from moxi_rounds.cli import main
from moxi_rounds.errors import Refused, RoundsError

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
            more: str = "", timeout_s: float = 60, pick: str | None = None) -> None:
        assert self.first.table and self.second.table
        homes = {"first": str(self.first.home), "second": str(self.second.home)}
        words = shlex.join([PY, str(self.play), str(self.plans), json.dumps(homes)])
        table = [f"command = {json.dumps(words)}", f"timeout_s = {timeout_s}"]
        if pick is not None:
            table += [f"scoped = {json.dumps(words + ' {base}')}",
                      f"pick = {{ command = {json.dumps(shlex.join([PY, '-c', pick]))} }}"]
            more = 'land = "queue"\n' + more
        self.write_config(
            f"[projects.proj-a]\ncheck = {{ {', '.join(table)} }}\n"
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
    assert "was lost mid-run: " in cut["why"] and found.exit_code == 1
    assert "nothing is recorded" not in cut["why"]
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
    with pytest.raises(Refused, match="was lost mid-run, so nothing is recorded"):
        check(lane="first")
    assert ends.cuts == [] and ran(ends.path) == []


# -- after a cut ------------------------------------------------------------------------------

#: A check in another process, which ends for good as `write.record` gives back its
#: `argv[1]`th record.
ENDS_AFTER = f"""
import os, sys
from moxi_rounds import checking, write
record, left = write.record, [int(sys.argv[1])]
def counted(*args, **options):
    found = record(*args, **options)
    left[0] -= 1
    if not left[0]:
        os._exit(9)
    return found
write.record = counted
checking.check({ROUND!r}, "B1", by="coder", if_due=True)
"""


def results(path) -> list[tuple]:
    """The place and the exit code of each run that has a result."""
    return [(one["place"], one["exit_code"]) for one in ran(path)]


def cut_by(ends) -> list[tuple]:
    return [(one["place"], one["cause"]) for one in ends.cuts]


def lost_once(monkeypatch) -> None:
    """The next lane that takes a build is lost mid-run; the ones after it are not."""
    finish, left = sending.PollSession.finish, [1]

    def loses(poll, **options):
        if not left:
            return finish(poll, **options)
        left.pop()
        raise sending.Lost(poll.name, f"lane {poll.name} was lost mid-run")

    monkeypatch.setattr(sending.PollSession, "finish", loses)


@pytest.mark.parametrize("order, cut_at, runs_at", [
    ('["first", "here"]', "first", "here"), ('["here", "first"]', "here", "first"),
    ('["first", "second"]', "first", "second")])
@pytest.mark.parametrize("wait", [True, False])
def test_a_cut_check_goes_on_at_the_next_place_in_the_same_command(
        ends, order, cut_at, runs_at, wait):
    ends.set(order)
    ends.plays(**{cut_at: "75"})
    said: list[str] = []
    found = check(say=said.append, wait=wait)
    assert found.passed and ends.runs == [cut_at, runs_at]
    assert cut_by(ends) == [(cut_at, "command")] and results(ends.path) == [(runs_at, 0)]
    [over] = found.event["passed_over"]
    assert over["place"] == cut_at and "used up at this tip: command (" in over["why"]
    assert any("no result (command)" in one for one in said) and nothing_held()


def test_a_check_refused_after_a_cut_names_the_cut_it_recorded(ends, holder, monkeypatch):
    give_back = check_driver.Driver.give_back

    def another_check_comes(driver) -> None:
        give_back(driver)
        holder(build_lock())

    monkeypatch.setattr(check_driver.Driver, "give_back", another_check_comes)
    ends.set('["first", "here"]')
    ends.plays(first="75")
    with pytest.raises(Refused, match="another check of .* runs or waits") as caught:
        check(wait=False)
    [done] = caught.value.done
    assert "lane first: no result (command)" in done
    assert "nothing written" not in str(caught.value)
    assert cut_by(ends) == [("first", "command")] and ends.runs == ["first"]
    assert nothing_held()


@pytest.mark.parametrize("code", [1, 74])
def test_a_red_after_a_cut_ends_the_check_as_a_red(ends, code):
    ends.set('["first", "here", "second"]')
    ends.plays(first="75", here=str(code))
    assert check().exit_code == code
    assert ends.runs == ["first", "here"] and results(ends.path) == [("here", code)]


def test_a_red_is_no_cut_and_asks_no_other_place(ends):
    ends.set('["first", "here"]')
    ends.plays(first="1")
    assert check().exit_code == 1
    assert ends.runs == ["first"] and ends.cuts == []


def test_a_place_that_lost_the_check_is_asked_again_after_the_others(ends, monkeypatch):
    lost_once(monkeypatch)
    ends.set('["first", "second", "here"]')
    ends.plays(second="75", here="75")
    found = check()
    assert ends.runs == ["second", "here", "first"]
    assert cut_by(ends) == [("first", cloud_check.LOST), ("second", "command"),
                            ("here", "command")]
    assert found.passed and found.event["place"] == "first" and nothing_held()


def test_a_place_that_lost_the_check_twice_is_used_up(ends):
    ends.first.ssh = [PY, "-c", GONE]
    ends.set('["first"]')
    with pytest.raises(check_places.AllUsedUp, match="lost, then lost"):
        check()
    assert cut_by(ends) == [("first", cloud_check.LOST)] * 2 and ran(ends.path) == []
    assert nothing_held()


@POSIX_SIGNAL
def test_no_place_runs_a_check_more_than_twice_at_one_tip(ends):
    ends.set('["first", "here", "second"]')
    ends.plays(**dict.fromkeys(["first", "here", "second"], "killed " * 5))
    for _again in range(2):
        with pytest.raises(check_places.AllUsedUp):
            check(if_due=True)
    assert ends.runs == ["first", "here", "second"] * 2 and nothing_held()


def test_with_every_place_used_up_the_command_exits_1_and_says_what_to_do(ends, capsys):
    ends.set('["first", "here"]')
    ends.plays(first="75", here="75")
    for if_due in ([], ["--if-due"], ["--no-wait"]):
        assert main(["check", ROUND, "B1", *if_due]) == 1
        said = capsys.readouterr().err
        for words in ("lane first: used up at this tip: command", "this machine: used up",
                      "[projects.proj-a.lanes.first]", "leaving it out of check_places",
                      f"moxi rounds check {ROUND} B1 --local", "--lane NAME"):
            assert words in said
    assert ends.runs == ["first", "here"] and len(ends.cuts) == 2


def test_with_a_place_that_did_not_start_it_the_command_exits_75_and_a_rerun_asks_that_one(
        ends, capsys):
    ends.set('["first", "second"]', second=f"preflight = [{json.dumps(NOT_READY)}]")
    ends.plays(first="75")
    assert main(["check", ROUND, "B1", "--if-due"]) == 75
    said = capsys.readouterr().err
    assert "lane first: used up" in said and "lane second: " in said
    ends.set('["first", "second"]')
    assert main(["check", ROUND, "B1", "--if-due"]) == 0
    assert ends.runs == ["first", "second"] and results(ends.path) == [("second", 0)]


def test_a_lane_whose_send_fails_otherwise_is_out_for_the_command(ends, monkeypatch):
    def fails(_poll, **_options):
        raise RoundsError("the bundle for the lane could not be made")

    monkeypatch.setattr(sending.PollSession, "finish", fails)
    ends.set('["first", "here"]')
    for wait in (True, False):
        found = check(wait=wait)
        [over] = found.event["passed_over"]
        assert over == {"place": "first",
                        "why": "lane first: the bundle for the lane could not be made"}
    assert ends.runs == ["here"] * 2 and ends.cuts == [] and nothing_held()


def test_a_named_place_that_is_cut_ends_the_check_there(ends):
    ends.set('["first", "here"]')
    ends.plays(here="75")
    assert isinstance(check(local=True), checking.Cut)
    assert ends.runs == ["here"]


def test_the_full_check_goes_on_too_and_counts_its_own_cuts(ends):
    ends.set('["here", "first"]')
    ends.plays(here="75 0")
    assert check(full=True).passed
    assert ends.runs == ["here", "first"] and [one["full"] for one in ends.cuts] == [True]
    # The scoped check goes by its own cuts, so this machine is no used-up place of it.
    assert check().passed and ends.runs == ["here", "first", "here"]


def test_nothing_of_the_cut_run_is_held_as_the_next_place_is_asked(ends, monkeypatch):
    ends.set('["here", "first", "second"]')
    ends.plays(here="75", first="75")
    free: list[bool] = []
    take = check_driver.Driver.take

    def takes(driver, *args, **options):
        free.append(is_free(checking.lock_file()) and is_free(build_lock())
                    and nothing_held())
        return take(driver, *args, **options)

    monkeypatch.setattr(check_driver.Driver, "take", takes)
    assert check().passed
    assert free == [True] * 3 and is_free(build_lock())


def test_a_kept_place_in_the_line_goes_with_the_cut_and_a_priority_stays(ends, monkeypatch):
    ends.set('["first", "second"]')
    ends.plays(first="75")
    kept = {"line_n": 7, "priority": 2, "priority_by": "coder"}
    monkeypatch.setattr(precheck_owed, "run_owed", lambda *_args, **_options: (None, kept))
    tickets: list[dict] = []
    take = check_line.take
    monkeypatch.setattr(check_line, "take", lambda path, fields: (
        tickets.append(fields), take(path, fields))[1])
    assert check(if_due=True).passed
    assert [(one.get("line_n"), one["priority"]) for one in tickets] == [(7, 2), (None, 2)]


def test_the_next_place_is_asked_at_the_builds_level_as_it_is_then(ends, monkeypatch):
    ends.set('["first", "second"]')
    ends.plays(first="75")
    set_level(ends.path, "priority", side="before", rank=2)
    take_place, take = check_driver.Driver.take, check_line.take
    takes, tickets = [], []

    def takes_again(driver, *args, **options):
        takes.append(True)
        if len(takes) == 2:
            set_level(ends.path, "low", side="after", rank=1)
        return take_place(driver, *args, **options)

    monkeypatch.setattr(check_driver.Driver, "take", takes_again)
    monkeypatch.setattr(check_line, "take", lambda path, fields: (
        tickets.append(fields), take(path, fields))[1])
    assert check().passed
    assert [(one["level_order"], one["rank"]) for one in tickets] == [(-1, 2), (1, 1)]


def test_a_build_parked_as_its_check_is_cut_asks_no_place_until_it_is_released(
        ends, monkeypatch):
    ends.set('["first", "second"]')
    ends.plays(first="75")
    monkeypatch.setattr(checking, "LEVEL_READ_S", 0.05)
    take_place, out = check_driver.Driver.take, checking._LevelWatch.out_of_line
    takes, runs_while_parked = [], []

    def takes_again(driver, *args, **options):
        takes.append(True)
        if len(takes) == 2:
            set_level(ends.path, "parked", side="after", runs="never")
        return take_place(driver, *args, **options)

    def waits_out(watch, *args, **options):
        runs_while_parked.append(ends.runs)
        assert check_line.records(checking.lock_file()) == []
        set_level(ends.path, "priority", side="before")
        return out(watch, *args, **options)

    monkeypatch.setattr(check_driver.Driver, "take", takes_again)
    monkeypatch.setattr(checking._LevelWatch, "out_of_line", waits_out)
    assert check().passed
    assert runs_while_parked == [["first"]] and ends.runs == ["first", "second"]


def test_an_update_that_comes_with_the_run_is_let_in_between_two_places(
        ends, update, monkeypatch):  # noqa: F811
    ends.set('["first", "here"]')
    ends.plays(first="75")
    finish = sending.PollSession.finish

    def comes(poll, **options):
        update.start()
        return finish(poll, **options)

    monkeypatch.setattr(sending.PollSession, "finish", comes)
    met(update)
    assert ends.runs == ["first"] and cut_by(ends) == [("first", "command")]
    assert check().passed and ends.runs == ["first", "here"]


def test_the_launchers_count_is_left_and_joined_again_for_each_place(ends, count):  # noqa: F811
    ends.set('["first", "second"]')
    ends.plays(first="75")
    assert check().passed
    assert count.calls == ["leave", "rejoin:False"] * 2


@pytest.mark.parametrize("records, runs, code", [(1, ["first"], None),
                                                 (2, ["first", "here"], 0)])
def test_a_process_that_ends_after_a_record_leaves_the_rest_to_the_next_run(
        ends, records, runs, code):
    ends.set('["first", "here"]')
    ends.plays(first="75")
    done = subprocess.run([PY, "-c", ENDS_AFTER, str(records)], check=False,
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 9, done.stderr
    assert ends.runs == runs and cut_by(ends) == [("first", "command")]
    assert [one["exit_code"] for one in ran(ends.path)] == ([] if code is None else [code])
    found = check(if_due=True)
    assert isinstance(found, checking.Ran if code is None else checking.NotRun)
    assert ends.runs == ["first", "here"] and results(ends.path) == [("here", 0)]


def test_a_cut_run_on_record_from_before_the_list_holds_no_check_back(ends):
    ends.set(None)
    ends.plays(here="75")
    assert check(urgent=True).exit_code == 75
    assert isinstance(check(if_due=True), checking.NotRun)
    ends.set('["here"]')
    assert check(if_due=True).passed
    assert ends.runs == ["here"] * 2
