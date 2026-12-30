"""Build throughput: the five figures from a hand-built queue file, each red batch's
cause, the rule at its edges, the watcher's messages and its pace, and the verb."""

from __future__ import annotations

import os
import textwrap
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from test_queue_join import ROUND, configure, repo, round_log  # noqa: F401 -- fixtures

from moxi_rounds import batching, ci_times, folders, lander, queue_file, throughput, write
from moxi_rounds.cli import main
from moxi_rounds.errors import NoLog, Unreadable
from moxi_rounds.throughput import Measure, Records, verdict

REPO = "proj-a"
#: The time the tests' records are placed from, and the verb's now: a fixed noon, so no
#: span a test builds from it crosses a UTC midnight, whenever the run starts.
NOW = datetime(2026, 6, 10, 12, 0, tzinfo=timezone.utc)


def ago(hours: float = 0, *, days: float = 0) -> str:
    return ci_times.iso(NOW - timedelta(hours=hours, days=days))


def hours_since(at: datetime) -> float:
    return (NOW - at).total_seconds() / 3600


def records(events, *, checks=None, attempts=(), unread=None, now=NOW) -> Records:
    """The records of a hand-built queue file, the passing checks by commit (each as
    hours before now) and the CI attempts."""
    found = Records(repo=REPO, now=now, events=list(events))
    found.checks = {tip: [now - timedelta(hours=one) for one in hours]
                    for tip, hours in (checks or {}).items()}
    for event in found.events:
        for run in throughput._runs_of(event):
            found.named.setdefault(run, ci_times.when(event["at"]))
    found.timings = ci_times.Timings(
        attempts={str(index): [one] for index, one in enumerate(attempts)},
        unread=dict(unread or {}))
    return found


def landed(tip: str, hours: float, name: str = ROUND, stage: str = "B1", **more) -> dict:
    return {"event": "landed", "at": ago(hours), write.ROUND: name, "stage": stage,
            "tip": tip, **more}


def join(tip: str, hours: float, name: str = ROUND, stage: str = "B1") -> dict:
    return {"event": "join", "at": ago(hours), write.ROUND: name, "stage": stage, "tip": tip}


def batch(batch_id: str, hours: float, *readings, members=(), source=None, local=None,
          ended: bool = True, more=()) -> list[dict]:
    """A batch built `hours` ago, its CI readings, its local run's exit code, and its
    end a little later."""
    built = {"event": "batch", "state": "built", "id": batch_id, "at": ago(hours),
             "target": "main",
             "members": [{write.ROUND: name, "stage": stage, "tip": tip}
                         for name, stage, tip in members]}
    if source is not None:
        built["source"] = [source, 0]
    found = [built]
    found += [{"event": "run", "kind": "read", "batch": batch_id, "reading": one,
               "at": ago(hours - 0.1)} for one in readings]
    if local is not None:
        found.append({"event": "run", "kind": "local", "batch": batch_id,
                      "exit_code": local, "at": ago(hours - 0.1)})
    found += [{"at": ago(hours - 0.15), **one} for one in more]
    if ended:
        found.append({"event": "batch", "state": "ended", "id": batch_id,
                      "at": ago(hours - 0.2)})
    return found


@pytest.fixture(autouse=True)
def no_github(monkeypatch):
    """No test reads GitHub: a run asked of the stand-in reads as failed."""

    def fetch(run, *, cwd, slug):
        raise ci_times.ci.ReadFailed(["gh"], "no GitHub in a test")

    monkeypatch.setattr(ci_times, "fetch_jobs", fetch)


@pytest.fixture(autouse=True)
def pinned_now(monkeypatch):
    """The verb reads `NOW` as now."""
    monkeypatch.setattr(throughput, "utc_now", lambda: NOW)


# -- a round's events --------------------------------------------------------------------

def test_round_events_reads_a_log_and_gives_nothing_for_one_that_cant_be_read(
        round_log):  # noqa: F811
    assert [one["type"] for one in throughput.round_events(ROUND)] == ["round.opened"]
    assert throughput.round_events("proj-a/no-such-round") == []
    assert throughput.round_events("not-a-round-name") == []
    with round_log.open("ab") as fh:
        fh.write(b"not an event\n")
    assert throughput.round_events(ROUND) == []
    round_log.write_bytes(b"")
    assert throughput.round_events(ROUND) == []


def test_round_events_takes_the_home_given_and_hands_over_why_a_log_cant_be_read(
        round_log, monkeypatch):  # noqa: F811
    home = folders.home("proj-a")

    def again(project, settings=None):
        raise AssertionError("the project's folder was worked out again")

    monkeypatch.setattr(folders, "home", again)
    unread: list = []
    found = throughput.round_events(ROUND, home=home, unread=unread)
    assert [one["type"] for one in found] == ["round.opened"] and unread == []
    with round_log.open("ab") as fh:
        fh.write(b"not an event\n")
    assert throughput.round_events(ROUND, home=home, unread=unread) == []
    (exc,) = unread
    assert isinstance(exc, Unreadable) and (exc.line, exc.problem) == (
        2, "does not parse as JSON")
    round_log.write_bytes(b"")
    unread.clear()
    assert throughput.round_events(ROUND, home=home, unread=unread) == []
    assert isinstance(unread[0], Unreadable) and "the file is empty" in unread[0].problem
    unread.clear()
    assert throughput.round_events("proj-a/no-such-round", home=home, unread=unread) == []
    assert isinstance(unread[0], NoLog)


# -- the figures -------------------------------------------------------------------------

def test_landed_and_check_to_land_count_each_landing_and_its_newest_passing_check():
    found = throughput.figures(records(
        [landed("a", 5), landed("b", 3, stage="B2"), landed("c", 2, stage="B3")],
        # two checks of a: the newest at or before the landing counts; c has none
        checks={"a": [9, 7, 1], "b": [4]}), NOW - timedelta(days=1), NOW)
    assert found.landed == 3 and found.no_check == 1
    assert sorted(found.to_land_s) == [3600.0, 7200.0]


def test_a_passing_check_is_one_rule_that_the_records_and_any_reader_share():
    events = [{"type": "check.ran", "step": "check", "exit_code": 0, "commit": "a",
               "at": ago(9)},
              {"type": "check.ran", "step": "check", "exit_code": 0, "commit": "a",
               "at": ago(1)},
              {"type": "check.ran", "step": "check", "exit_code": 0, "commit": "a",
               "at": "yesterday"},
              {"type": "check.ran", "step": "check", "exit_code": 1, "commit": "a",
               "at": ago(4)},
              {"type": "check.ran", "step": "render", "exit_code": 0, "commit": "a",
               "at": ago(3)},
              {"type": "check.ran", "step": "check", "exit_code": 0, "at": ago(3)}]
    checks = throughput.passing_checks(events)
    assert checks == {"a": [NOW - timedelta(hours=9), NOW - timedelta(hours=1)]}
    found = Records(repo=REPO, now=NOW, events=[], checks=checks)
    for at in (NOW - timedelta(hours=10), NOW - timedelta(hours=5), NOW):
        assert found.check_before("a", at) == throughput.check_before(checks, "a", at)
    assert throughput.check_before(checks, "a", NOW - timedelta(hours=5)) == (
        NOW - timedelta(hours=9))
    assert throughput.check_before(checks, "b", NOW) is None


def test_a_member_waiting_counts_in_the_alerts_check_to_land_at_its_age_so_far():
    events = [join("a", 10), landed("a", 9), join("w", 8, stage="B2"),
              join("x", 7, stage="B3"), {"event": "left", "at": ago(6), write.ROUND: ROUND,
                                         "stage": "B3", "tip": "x"}]
    found = records(events, checks={"a": [10], "w": [6]})
    window = throughput.figures(found, NOW - timedelta(days=1), NOW, waiting=True)
    assert window.to_land_s == [3600.0] and window.waiting_s == [6 * 3600.0]
    assert window.check_to_land_s == (3600.0 + 6 * 3600.0) / 2
    assert throughput.figures(found, NOW - timedelta(days=1), NOW).waiting_s == []


def test_each_judged_batch_counts_and_each_red_one_has_its_cause():
    m1, m2 = (ROUND, "B1", "t1"), (ROUND, "B2", "t2")
    events = [
        *batch("own", 10, "red"),
        {"event": "ejected", "at": ago(9.7), write.ROUND: ROUND, "stage": "B9", "tip": "t9",
         "batch": "own", "reason": "CI red: test_x failed"},
        # a confirmation of its own whose member was ejected: own
        *batch("conf", 10, "red"),
        {"event": "ejected", "at": ago(9.7), write.ROUND: ROUND, "stage": "B8", "tip": "t8",
         "batch": "other", "confirmation": "conf", "reason": "CI red: confirmed"},
        *batch("flaky", 10, "red", more=[{"event": "flaky", "batch": "flaky"}]),
        *batch("main", 10, "red", more=[{"event": "run", "kind": "excused",
                                         "batch": "main"}]),
        *batch("rerun", 10, "red", "green"),
        # halved: red, then each half green and every member landed at its tip
        *batch("halved", 10, "red", members=[m1, m2]),
        *batch("half-1", 9, "green", members=[m1], source="halved"),
        *batch("half-2", 9, "green", members=[m2], source="halved"),
        landed("t1", 8.5), landed("t2", 8.5, stage="B2"),
        *batch("lost", 10, "red", members=[(ROUND, "B7", "t7")]),
        *batch("local", 10, local=1),
        *batch("green", 10, "green"),
        *batch("unread", 10),
        *batch("running", 10, "red", ended=False),
    ]
    found = throughput.figures(records(events), NOW - timedelta(days=1), NOW)
    assert (found.red, found.judged) == (8, 11)
    assert found.causes == {"own": 2, "flake": 3, "main": 1, "unknown": 2}
    assert throughput.cause_of(records(events), "running") == "open"
    assert throughput.cause_of(records(events), "local") == "unknown"


def test_a_red_batch_whose_regroup_was_ejected_as_red_is_its_own():
    events = [*batch("first", 10, "red"),
              *batch("second", 9, "red", source="first"),
              {"event": "ejected", "at": ago(8), write.ROUND: ROUND, "stage": "B1",
               "tip": "t", "batch": "second", "reason": "CI red: test_y failed"}]
    assert throughput.cause_of(records(events), "first") == "own"


def test_runner_wait_and_run_length_are_the_medians_of_the_attempts_in_the_window():
    def attempt(hours, length_s, waits):
        return ci_times.Attempt(run="r", attempt=1, created=NOW - timedelta(hours=hours),
                                length_s=length_s, waits_s=tuple(waits))

    found = throughput.figures(
        records([], attempts=[attempt(2, 600.0, [1.0, 3.0]), attempt(3, None, [5.0]),
                              attempt(30, 9000.0, [900.0])]),
        NOW - timedelta(days=1), NOW)
    assert found.waits_s == [1.0, 3.0, 5.0] and found.lengths_s == [600.0]


# -- the rule ----------------------------------------------------------------------------

def test_check_to_land_is_worse_at_one_and_a_half_times_and_thirty_minutes_more():
    base = Measure(3600.0, 10)
    assert verdict("check-to-land", Measure(5400.0, 5), base) == throughput.WORSE
    assert verdict("check-to-land", Measure(5399.0, 5), base) == throughput.SAME
    # 1.5 times, but less than 30 minutes past it
    assert verdict("check-to-land", Measure(2700.0, 5), Measure(1800.0, 10)) == (
        throughput.SAME)
    assert verdict("check-to-land", Measure(1800.0, 5), Measure(5400.0, 10)) == (
        throughput.BETTER)


def test_red_rate_is_worse_at_one_and_a_half_times_and_fifteen_points_more():
    assert verdict("red-rate", Measure(0.6, 5), Measure(0.4, 10)) == throughput.WORSE
    assert verdict("red-rate", Measure(0.59, 5), Measure(0.4, 10)) == throughput.SAME
    assert verdict("red-rate", Measure(0.35, 5), Measure(0.2, 10)) == throughput.WORSE
    assert verdict("red-rate", Measure(0.34, 5), Measure(0.2, 10)) == throughput.SAME


@pytest.mark.parametrize("metric, floor", [("runner-wait", 300.0), ("run-length", 600.0)])
def test_a_ci_timing_is_worse_past_its_floor_and_too_few_unless_its_runs_were_read(
        metric, floor):
    base = Measure(floor * 2, 10)
    assert verdict(metric, Measure(floor * 3, 5), base) == throughput.WORSE
    assert verdict(metric, Measure(floor * 3 - 1, 5), base) == throughput.SAME
    assert verdict(metric, Measure(floor * 3, 5, whole=False), base) == throughput.TOO_FEW


def test_landed_is_worse_at_two_thirds_of_the_baselines_day_and_three_fewer():
    base = Measure(10.0, 70)
    assert verdict("landed", Measure(6.0, 6), base) == throughput.WORSE
    assert verdict("landed", Measure(7.0, 7), base) == throughput.SAME
    # two thirds, but fewer than three short
    assert verdict("landed", Measure(4.0, 4), Measure(6.0, 42)) == throughput.SAME
    assert verdict("landed", Measure(15.0, 15), base) == throughput.BETTER


def test_too_few_in_the_baseline_or_the_window_is_never_compared():
    assert verdict("check-to-land", Measure(9000.0, 5), Measure(60.0, 9)) == (
        throughput.TOO_FEW)
    assert verdict("check-to-land", Measure(9000.0, 4), Measure(60.0, 10)) == (
        throughput.TOO_FEW)
    assert verdict("landed", Measure(0.0, 0), Measure(1.0, 9)) == throughput.TOO_FEW


def week_of_landings(per_day: int, *, start_days: float = 1.5, checked=True) -> list:
    """`per_day` landings a day over the 7 days before the last 24 hours, each checked
    an hour before it landed."""
    found = []
    for day in range(7):
        for index in range(per_day):
            hours = (start_days + day) * 24 + index * 0.5
            found.append(landed(f"b{day}-{index}", hours, stage=f"B{day}{index}"))
    return found


def test_landed_is_worse_only_while_a_member_waits():
    events = [*week_of_landings(10), landed("w0", 3, stage="X0")]
    assert throughput.compare(records(events)).verdicts["landed"] == throughput.SAME
    events.append(join("w1", 2, stage="X1"))
    comparison = throughput.compare(records(events))
    assert comparison.verdicts["landed"] == throughput.WORSE and comparison.waiting == 1


# -- the watcher -------------------------------------------------------------------------

class Comms:
    """A stand-in for the shared teller API: every send reaches its name."""

    def __init__(self):
        self.sent = []
        self.queue_owner_name = "owner"

    def queue_owner(self):
        return self.queue_owner_name

    def tell(self, module, sender, key, to, text, *, to_queue_owner=False, fields=None,
             why_nobody="", **_options):
        names = list(dict.fromkeys([
            *([self.queue_owner_name] if to_queue_owner and self.queue_owner_name else []),
            *(to or []),
        ]))
        held_fields = dict(fields or {})
        self.sent.append(SimpleNamespace(
            to=names, text=text, key=tuple(key), fields=held_fields,
            why_nobody=why_nobody))
        sends = tuple(SimpleNamespace(
            to=(name,), state="sent",
            tries=(SimpleNamespace(outcome="sent", why="", message_id="m-1"),),
            deliveries={name: "live"}, message_id="m-1", why="")
            for name in names)
        return SimpleNamespace(key=tuple(key), text=text, fields=held_fields, sends=sends,
                               state="told", why="")


@pytest.fixture
def watched(repo, configure, monkeypatch):  # noqa: F811 -- the fixture
    """A queue project with a director, its rounds' checks and rulings stood in for,
    and `put(events)` to write its queue file."""
    configure('director = "boss"')
    checks: dict[str, list[dict]] = {}
    monkeypatch.setattr(throughput, "round_events", lambda name, settings=None: [
        {"type": "check.ran", "step": "check", "exit_code": 0, "commit": tip, "at": at}
        for tip, ats in checks.items() for at in ats])
    monkeypatch.setattr(throughput, "rulings_of", lambda repo, settings=None: [
        throughput.Ruling("S7", NOW - timedelta(hours=3), "Build throughput is tracked")])

    def put(events, *, checked: dict | None = None):
        for event in events:
            queue_file.append(REPO, event)
        for tip, hours in (checked or {}).items():
            checks.setdefault(tip, []).append(ago(hours))

    return put


def slow_week(put, *, waiting_stage: str = "W1"):
    """A week of landings an hour after their checks, and today's landings ten hours
    after theirs, with a member waiting."""
    events, checked = [], {}
    for day in range(7):
        for index in range(2):
            hours = (2 + day) * 24 + index
            events.append(landed(f"b{day}-{index}", hours, stage=f"B{day}{index}"))
            checked[f"b{day}-{index}"] = hours + 1
    for index in range(5):
        events.append(landed(f"t{index}", 2 + index, stage=f"T{index}"))
        checked[f"t{index}"] = 12 + index
    events.append(join("w", 1, stage=waiting_stage))
    put(events, checked=checked)


def told(about: str = throughput.ABOUT) -> list[dict]:
    return [one for one in queue_file.read(REPO).told if one.get("about") == about]


def test_the_director_is_told_once_a_day_of_each_metric_worse_now(watched):
    slow_week(watched)
    comms = Comms()
    watcher = throughput.Watcher(REPO, comms=comms, clock=NOW.timestamp)
    watcher.check(NOW)
    watcher.check(NOW)
    source = f"throughput:proj-a:{NOW:%Y-%m-%d}:check-to-land:boss"
    assert [(one["key"], one["owner"], one["source_key"], one["metrics"])
            for one in told()] == [
                (f"{source}:owner", True, source, ["check-to-land"]),
                (f"{source}:boss", False, source, ["check-to-land"]),
            ]
    (sent,) = comms.sent
    assert sent.to == ["owner", "boss"]
    text = sent.text
    assert text.startswith("For the director of proj-a: build throughput worsened in the "
                           f"24 hours to {NOW:%Y-%m-%d %H:%M} UTC, against the 7 days "
                           "before.")
    assert "- check-to-land: 600 min (5 landed, 0 waiting), against 60 min" in text
    ruling = throughput.ruling_words(throughput.rulings_of(REPO)[0], NOW)
    assert ruling.startswith("S7 ") and ruling.endswith(' "Build throughput is tracked"')
    assert f"Standing rulings recorded in the 48 hours before, newest first: {ruling}" in text
    assert "Every figure and the full lists: moxi rounds throughput --repo proj-a" in text
    assert sent.fields["source_key"] == source
    assert {one["day"] for one in told()} == {f"{NOW:%Y-%m-%d}"}


def test_a_metric_worse_later_the_same_day_is_told_alone(watched):
    slow_week(watched)
    comms = Comms()
    throughput.Watcher(REPO, comms=comms).check(NOW)
    reds = [event for index in range(10)
            for event in batch(f"base{index}", 30 + index, "green")]
    reds += [event for index in range(5) for event in batch(f"now{index}", 3, "red")]
    watched(reds)
    throughput.Watcher(REPO, comms=comms).check(NOW)
    assert {one["source_key"]: one["metrics"] for one in told()} == {
        f"throughput:proj-a:{NOW:%Y-%m-%d}:check-to-land:boss": ["check-to-land"],
        f"throughput:proj-a:{NOW:%Y-%m-%d}:red-rate:boss": ["red-rate"],
    }
    assert "- red rate: 100 % (5 of 5: unknown 5), against 0 %" in comms.sent[1].text


def test_a_message_counts_on_the_day_its_check_ran_not_the_day_it_was_written(repo):  # noqa: F811
    day_end = NOW.replace(hour=23, minute=59, second=59)
    written = ci_times.iso(day_end + timedelta(seconds=2))
    queue_file.append(REPO, {"event": "told", "at": written, "about": throughput.ABOUT,
                             "key": "k1", "metrics": ["red-rate"], "day": f"{NOW:%Y-%m-%d}"})
    queue_file.append(REPO, {"event": "told", "at": written, "about": throughput.ABOUT,
                             "key": "k2", "metrics": ["landed"]})
    queue = queue_file.read(REPO)
    assert throughput.told_today(queue, day_end) == {"red-rate"}
    assert throughput.told_today(queue, day_end + timedelta(hours=1)) == {"landed"}


def test_a_project_with_no_director_tells_the_owner(watched, configure):
    configure()
    slow_week(watched)
    comms = Comms()
    throughput.Watcher(REPO, comms=comms).check(NOW)
    (record,) = told()
    assert record["delivery"] == "live" and record["owner"] is True
    assert record["key"] == f"{record['source_key']}:owner"
    assert comms.sent[0].to == ["owner"]
    assert comms.sent[0].why_nobody == "no director set"


def test_the_watcher_checks_on_its_first_call_and_then_once_an_hour(monkeypatch):
    clock = iter([0.0, 10.0, throughput.WATCH_S - 1, throughput.WATCH_S, 4000.0])
    ran = []
    monkeypatch.setattr(throughput.Watcher, "check", lambda self, now: ran.append(now))
    watcher = throughput.Watcher(REPO, clock=lambda: next(clock))
    for _ in range(5):
        watcher.tell_if_due()
    assert [one.timestamp() for one in ran] == [0.0, throughput.WATCH_S]


def test_a_raising_read_is_said_and_the_landers_step_goes_on(monkeypatch, capsys):
    stepped = []

    def check(self, now):
        raise RuntimeError("gh broke")

    def run(repo, *, say, step, teller=None):
        step(repo)
        step(repo)

    monkeypatch.setattr(throughput.Watcher, "check", check)
    monkeypatch.setattr(lander, "run", run)
    monkeypatch.setattr(batching, "step", lambda repo, *, say: stepped.append(repo))
    assert main(["land", "--repo", REPO]) == 0
    assert stepped == [REPO, REPO]
    assert capsys.readouterr().out.count("lander of proj-a: throughput: gh broke") == 1


# -- expected effects --------------------------------------------------------------------

DESIGN = """
# A design

```toml rounds
[[expect]]
metric = "red-rate"
way = "down"

[[expect]]
metric = "check-to-land"
way = "down"
```
"""


@pytest.fixture
def expecting(round_log, configure):  # noqa: F811 -- the fixture
    (round_log.parent / "design.md").write_text(textwrap.dedent(DESIGN).lstrip(),
                                                encoding="utf-8")
    return round_log


def reds_around(at: datetime, *, before: int, after: int) -> list[dict]:
    """Ten judged batches in the 7 days before `at`, `before` of them red, and five in
    the days after, `after` of them red."""
    found = []
    for index in range(10):
        found += batch(f"b{index}", hours_since(at) + 24 + index,
                       "red" if index < before else "green")
    for index in range(5):
        found += batch(f"a{index}", hours_since(at) - 24 - index,
                       "red" if index < after else "green")
    return found


def test_round_says_too_soon_before_seven_days_have_passed(expecting, capsys):
    queue_file.append(REPO, {"event": "landed", "at": ago(days=2), write.ROUND: ROUND,
                             "stage": "B1", "tip": "a"})
    assert main(["throughput", "--round", ROUND]) == 0
    out = capsys.readouterr().out
    assert f"{ROUND}: red-rate expected down: 2 days of 7, too soon (- before, - so far)" \
        in out


def test_round_says_better_as_expected_and_too_few(expecting, capsys):
    at = NOW - timedelta(days=10)
    for event in [{"event": "landed", "at": ci_times.iso(at), write.ROUND: ROUND,
                   "stage": "B1", "tip": "a"}, *reds_around(at, before=5, after=0)]:
        queue_file.append(REPO, event)
    assert main(["throughput", "--round", ROUND]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out == [
        f"{ROUND}: red-rate expected down: 50 % (10 judged) before, 0 % (5) after: down, "
        "better, as expected",
        f"{ROUND}: check-to-land expected down: - (0) before, - (0) after: too few to "
        "compare"]


def test_round_refuses_a_design_with_no_expected_effect_and_a_round_not_landed(
        round_log, configure, expecting, capsys):
    assert main(["throughput", "--round", ROUND]) == 2
    assert "has no stage landed through a queue project's queue" in capsys.readouterr().err
    (round_log.parent / "design.md").write_text("# no block\n", encoding="utf-8")
    assert main(["throughput", "--round", ROUND]) == 2
    assert "design names no expected effect" in capsys.readouterr().err


def test_the_director_hears_a_rounds_effects_once_seven_days_after_it_landed(
        expecting, watched):
    at = NOW - timedelta(days=8)
    watched([{"event": "landed", "at": ci_times.iso(at), write.ROUND: ROUND, "stage": "B1",
              "tip": "a"}, *reds_around(at, before=5, after=0)])
    comms = Comms()
    throughput.Watcher(REPO, comms=comms).check(NOW)
    throughput.Watcher(REPO, comms=comms).check(NOW)
    source = f"expect:{ROUND}:{ci_times.iso(at)}:boss"
    records = [one for one in told() if one.get("source_key") == source]
    assert [(one["key"], one["owner"]) for one in records] == [
        (f"{source}:owner", True), (f"{source}:boss", False)]
    sent = [one for one in comms.sent if one.fields.get("source_key") == source]
    assert len(sent) == 1 and sent[0].to == ["owner", "boss"]
    record = records[0]
    assert ("- proj-a/a-round: red-rate expected down: 50 % (10 judged) before, 0 % (5) "
            "after: down, better, as expected") in record["text"]


def test_since_a_standing_ruling_compares_every_figure(watched, capsys, monkeypatch):
    at = NOW - timedelta(days=9)
    monkeypatch.setattr(throughput, "rulings_of", lambda repo, settings=None: [
        throughput.Ruling("S5", at, "Halve a red batch")])
    watched(reds_around(at, before=2, after=5))
    assert main(["throughput", "--repo", REPO, "--since", "S5"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "proj-a: the 7 days before against the 7 days after"
    assert out[3] == (f"  since S5 ({at:%Y-%m-%d %H:%M} UTC): red-rate: 20 % (10 judged) "
                      "before, 100 % (5) after: up, worse")
    assert len(out) == 1 + len(throughput.METRICS)
    assert main(["throughput", "--repo", REPO, "--since", "S6"]) == 2
    assert "proj-a has no standing ruling S6" in capsys.readouterr().err


def test_since_a_standing_ruling_skips_queue_projects_that_do_not_hold_it(
        watched, capsys, monkeypatch):
    at = NOW - timedelta(days=9)
    monkeypatch.setattr(lander, "queue_repos", lambda settings=None: [REPO, "proj-b"])
    monkeypatch.setattr(throughput, "rulings_of", lambda repo, settings=None: [
        throughput.Ruling("S5", at, "Halve a red batch")] if repo == REPO else [])
    watched(reds_around(at, before=2, after=5))
    assert main(["throughput", "--since", "S5"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "proj-a: the 7 days before against the 7 days after"
    assert all("proj-b" not in line for line in out)


def test_since_a_future_time_reports_zero_days_so_far(watched, capsys):
    watched([])
    future = ci_times.iso(NOW + timedelta(days=28))
    assert main(["throughput", "--repo", REPO, "--since", future]) == 0
    out = capsys.readouterr().out
    assert "landed: 0 days of 7, too soon" in out
    assert "landed: -" not in out


# -- the verb ----------------------------------------------------------------------------

def test_a_project_that_does_not_land_through_a_queue_is_refused(repo, configure, capsys):  # noqa: F811
    configure(land="finish")
    assert main(["throughput", "--repo", REPO]) == 2
    assert ("proj-a does not land through a queue: its figures come from the queue's "
            "records") in capsys.readouterr().err


def test_the_table_has_a_row_a_day_and_the_two_seven_day_rows(watched, capsys):
    watched([landed("a", 0.01)], checked={"a": 2})
    assert main(["throughput", "--repo", REPO, "--days", "3"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "proj-a: throughput, UTC days, medians with counts"
    assert out[1].split() == ["day", "landed", "check-to-land", "red/judged", "causes",
                              "own/flake/main/open/unknown", "runner", "wait", "run",
                              "length"]
    assert "no queue record" in out[2] and "no queue record" in out[3]
    assert out[4].split()[:2] == [f"{NOW:%Y-%m-%d}", "1"]
    assert out[5].startswith("7 days to now") and out[6].startswith("7 days before")
    assert out[7].startswith("last 24 hours against the 7 days before: nothing worse")


def test_landings_that_can_t_be_read_say_why(tmp_path, monkeypatch):
    read = records(batch("q1", 1))
    where = tmp_path / "gone"
    monkeypatch.setattr(throughput, "place", lambda *_args: where)

    def why() -> str:
        target, found, said = throughput.landings_on(read, None, NOW, NOW)
        assert (target, found) == ("main", [])
        return said

    with pytest.raises(OSError) as gone:
        os.scandir(where)
    assert why() == str(gone.value)
    where.mkdir()
    assert why().startswith("git log exited 128: ")
    monkeypatch.setattr(throughput, "GIT_TIMEOUT_S", 0)
    assert why() == "git gave no answer in 0 seconds"
