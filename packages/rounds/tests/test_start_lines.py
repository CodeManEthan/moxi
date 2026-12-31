"""The start lines: a lead's or the queue tender's session start reads its rounds' next
steps, what landed or failed since its seat's handoff, and for the tender the queue's
notices; within its time, and with any reader missing."""

from __future__ import annotations

import json
import shlex
import subprocess
import sys
import textwrap
import threading
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from conftest import own_path
from test_queue_read import Launcher, stand_in
from test_queue_read import job as queue_job

from moxi import paths, times
from moxi_rounds import listener, listeners, log, opening, queue_read, start_lines
from moxi_rounds import settings as own

LEAD = "lead-a"
ENV = {"MOXI_COMMS_NAME": f"{LEAD}@home"}
HANDOFF_AT = "2026-12-20T10:00:00.000000Z"
AFTER = "2026-12-21T09:30:00Z"


class Seats(Launcher):
    """The launcher stand-in with interface 13's and 15's reads."""

    def __init__(self, jobs=(), *, handoff=None, skipped=False, notices=(), fails=None):
        super().__init__(jobs)
        self.handoff, self.skipped, self.notices = handoff, skipped, list(notices)
        self.read_fails = fails
        self.handoffs_asked: list[tuple] = []

    def seat_handoff(self, key, *, cwd=None):
        self.handoffs_asked.append((key, cwd))
        if self.read_fails is not None:
            raise self.read_fails
        return self.handoff

    def start_skipped(self, env):
        if self.read_fails is not None:
            raise self.read_fails
        return self.skipped

    def queue_notices(self, since, *, needs=None):
        assert needs == "tender"
        return tuple(self.notices)


@pytest.fixture
def rounds_of(tmp_path, add_project, write_config, capsys):
    """`rounds_of(*slugs, lead=LEAD)`: open rounds of `proj-a` led by `lead`."""
    add_project("proj-a", notes_root=tmp_path / "notes")
    write_config("")

    def open_them(*slugs, lead=LEAD):
        for slug in slugs:
            opening.open_round(f"proj-a/{slug}", description="a placeholder round",
                               by="planner", lead=lead)
        capsys.readouterr()

    return open_them


@pytest.fixture
def no_tender(monkeypatch):
    monkeypatch.setattr(start_lines, "_is_tender", lambda key: False)


def lines(env=ENV, **kwargs):
    kwargs.setdefault("bound_s", 60.0)
    return start_lines.lines(env, cwd="/work", **kwargs)


def test_the_row_is_registered_on_start_beside_the_sweep():
    assert (("ready",), "moxi_rounds.listener:ready") in listeners.LISTENERS
    assert (("start",), "moxi_rounds.listener:start") in listeners.LISTENERS


def test_a_lead_reads_each_rounds_next_step_and_a_failed_job_since_its_handoff(
        rounds_of, monkeypatch, no_tender):
    rounds_of("one", "two")
    seats = stand_in(monkeypatch, Seats(
        [queue_job("job-9", "failed", name="proj-a/two", ended_at=AFTER)],
        handoff={"path": "/notes/handoffs/x.md", "written_at": HANDOFF_AT}))

    found = lines()

    assert found[0] == "rounds: you lead 2 open rounds."
    assert found[1].startswith("proj-a/two: next: ")
    assert found[2].startswith("proj-a/one: next: ")
    assert found[3] == (f"since {times.near(HANDOFF_AT)}: failed job-9 (proj-a/two B1 "
                        "build)")
    # One read of the queue, from no later than the handoff and at most the reach back.
    [asked] = seats.asked
    reach = datetime.now(timezone.utc) - timedelta(days=start_lines.QUEUE_DAYS)
    assert reach.timestamp() - 60 <= start_lines._epoch(asked) <= start_lines._epoch(
        HANDOFF_AT)
    assert seats.handoffs_asked == [(LEAD, "/work")]


def test_with_no_handoff_the_lines_read_the_last_day(rounds_of, monkeypatch, no_tender):
    rounds_of("one")
    stand_in(monkeypatch, Seats([queue_job("job-9", "failed", name="proj-a/one",
                                           ended_at=log.stamp())]))

    assert lines()[-1] == "in the last day: failed job-9 (proj-a/one B1 build)"


def test_a_session_with_no_comms_name_or_no_rounds_gets_nothing(rounds_of, monkeypatch,
                                                                no_tender):
    rounds_of("one", lead="someone-else")
    stand_in(monkeypatch, Seats())

    assert lines({}) == []
    assert lines() == []


def test_a_headless_launch_a_fork_or_a_nested_session_gets_nothing(rounds_of, monkeypatch,
                                                                   no_tender):
    rounds_of("one")
    stand_in(monkeypatch, Seats(skipped=True))

    assert lines() == []


def test_past_the_rounds_shown_the_rest_are_counted_with_the_command(
        rounds_of, monkeypatch, write_config, no_tender):
    rounds_of("one", "two", "three")
    write_config("[start_lines]\nrounds = 2\n")
    stand_in(monkeypatch, Seats())

    found = lines()

    assert found[0] == "rounds: you lead 3 open rounds."
    assert len(found) == 4
    assert found[3] == f"and 1 more: moxi rounds list --lead {LEAD}"


def test_the_lines_never_pass_start_lines_max(rounds_of, monkeypatch, write_config,
                                              no_tender):
    rounds_of("one", "two", "three", "four")
    write_config("[start_lines]\nmax = 3\n")
    stand_in(monkeypatch, Seats([queue_job("job-9", "failed", name="proj-a/one",
                                           ended_at=log.stamp())]))

    found = lines()

    assert len(found) == 3
    assert found[0] == "rounds: you lead 4 open rounds."
    assert found[1] == f"and 4 more: moxi rounds list --lead {LEAD}"
    assert found[2].startswith("in the last day: failed job-9")


def test_the_tender_reads_the_notices_that_need_it_and_the_rounds_the_queue_carries(
        rounds_of, monkeypatch):
    rounds_of("one", lead="someone-else")
    monkeypatch.setattr(start_lines, "_is_tender", lambda key: key == LEAD)
    stand_in(monkeypatch, Seats(
        [queue_job("job-1", "running", name="proj-a/one"),
         queue_job("job-2", "waiting", name="proj-a/two")],
        notices=[{"id": 1, "job_id": "job-7"}, {"id": 2, "job_id": "job-8"},
                 {"id": 3, "job_id": "job-9"}]))

    assert lines() == ["queue: 3 need you in the last day; first: job-7, job-8",
                       "rounds waiting on the queue: 2"]


def test_the_tender_is_comms_queue_owner_any_scope_left_off(monkeypatch):
    comms = SimpleNamespace(queue_owner=lambda: f"{LEAD}@home")
    monkeypatch.setattr(start_lines, "_load",
                        lambda name, interface: comms if name == "comms" else None)

    assert start_lines._is_tender(LEAD) is True
    assert start_lines._is_tender("other") is False


@pytest.mark.parametrize("installed, old", [(False, None), (True, "it offers 1 to 7")])
def test_without_the_launcher_or_with_an_older_one_the_lines_read_the_last_day(
        rounds_of, monkeypatch, no_tender, installed, old):
    rounds_of("one")
    stand_in(monkeypatch, Seats(), installed=installed, old=old)

    found = lines()

    assert found[0] == "rounds: you lead 1 open round."
    assert found[1].startswith("proj-a/one: next: ")
    assert "queue not read" in found[1]


def test_a_launcher_whose_reads_fail_still_gives_the_lines(rounds_of, monkeypatch,
                                                           no_tender):
    rounds_of("one")
    stand_in(monkeypatch, Seats(fails=RuntimeError("the launch log is busy")))

    assert lines()[0] == "rounds: you lead 1 open round."


def test_a_round_whose_log_cant_be_read_says_so(rounds_of, monkeypatch, no_tender):
    rounds_of("one")
    stand_in(monkeypatch, Seats())

    def unread(*_args, **_kwargs):
        raise OSError("the log can't be read")

    from moxi_rounds import next_step

    monkeypatch.setattr(next_step, "next_line", unread)

    assert lines()[1] == "rounds: proj-a/one unreadable"


def test_a_round_whose_log_cant_be_read_in_a_project_the_key_leads_says_so(
        rounds_of, monkeypatch, no_tender, tmp_path):
    from moxi import cli

    rounds_of("one", lead=None)
    rounds_of("two")
    assert cli.main(["projects", "set", "proj-a", "--lead", f"{LEAD}@home"]) == 0
    with log.round_log(tmp_path / "notes" / "rounds" / "one").open("ab") as fh:
        fh.write(b"not an event\n")
    stand_in(monkeypatch, Seats())

    found = lines()

    assert found[0] == "rounds: you lead 2 open rounds."
    assert found[1] == "rounds: proj-a/one unreadable"
    assert found[2].startswith("proj-a/two: next: ")


def test_landed_names_each_landing_recorded_since(rounds_of, monkeypatch, no_tender,
                                                  tmp_path):
    rounds_of("one")
    stand_in(monkeypatch, Seats())
    now = log.stamp()
    real = log.read_round

    def with_landings(path):
        return [*real(path),
                {"type": "finish.done", "stage": "B2", "at": now},
                {"type": "queue.landed", "stage": "B2", "at": now},
                {"type": "finish.done", "stage": "B1", "at": "2020-01-01T00:00:00Z"}]

    monkeypatch.setattr(log, "read_round", with_landings)

    assert lines()[-1] == "in the last day: landed proj-a/one B2"


def test_the_listener_answers_a_start_resume_or_clear_and_never_a_compaction(
        rounds_of, monkeypatch, no_tender):
    rounds_of("one")
    stand_in(monkeypatch, Seats())
    monkeypatch.setattr(start_lines, "_bound_s", lambda: 60.0)

    def event(source):
        return SimpleNamespace(event="start", source=source, env=ENV, cwd="/work")

    for source in start_lines.SOURCES:
        assert listener.start(event(source)).startswith("rounds: you lead 1 open round.")
    assert listener.start(event("compact")) is None
    assert listener.start(SimpleNamespace(event="ready", source="startup", env=ENV)) is None


def test_the_listener_gives_nothing_when_the_lines_fail(monkeypatch):
    def broken(*_args, **_kwargs):
        raise RuntimeError("no rounds here")

    monkeypatch.setattr(start_lines, "lines", broken)
    event = SimpleNamespace(event="start", source="startup", env=ENV, cwd="/work")

    assert listener.start(event) is None


def _turns_config(tmp_path, fenced, text: str) -> None:
    path = own_path(paths.Layout("turns").config_file(), tmp_path, fenced)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_the_bound_is_its_share_of_a_set_listen_wait(tmp_path, fenced):
    pytest.importorskip("moxi_turns")
    _turns_config(tmp_path, fenced, "[listen]\nwait_ms = 3000\n")

    assert start_lines._bound_s() == pytest.approx(3.0 * start_lines.ASK_SHARE)


@pytest.mark.parametrize("text", ["[listen\n", "[listen]\nwait_ms = \"soon\"\n"])
def test_the_bound_is_its_share_of_turns_default_where_its_config_cant_be_read(
        tmp_path, fenced, text):
    _turns_config(tmp_path, fenced, text)

    assert start_lines._bound_s() == pytest.approx(1.4)


class Queue(Seats):
    """`Seats` whose `stage_jobs` gives, as the launcher's does, the jobs that are open
    or ended after the time asked from."""

    def stage_jobs(self, ended_since):
        self.asked.append(ended_since)
        return tuple(job for job in self.jobs
                     if queue_read.is_open(job) or queue_read.ended_after(job, ended_since))


#: A check for proj-a, so a build's check is a step of its own.
CHECKED = ("[projects.proj-a]\ncheck = { command = "
           + json.dumps(shlex.join([sys.executable, "-c", "pass"])) + " }\n")


def test_a_job_that_failed_before_the_handoff_is_in_its_rounds_line_and_not_since(
        git_repo, tmp_path, write_config, capsys, monkeypatch, no_tender):
    from moxi import cli
    from moxi_rounds import commissioning, next_step

    name = "proj-a/a-round"
    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    write_config(CHECKED)
    opening.open_round(name, description="a placeholder round", by="planner",
                       flow="fix", lead=LEAD)
    log.append(log.round_log(tmp_path / "notes" / "rounds" / "a-round"), "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": []},
               by="planner")
    made = commissioning.commission(name, "B1", builder="coder", by="planner")
    type(git_repo)(made.worktree).commit("tool.py", "print('a tool')")
    capsys.readouterr()
    failed_at = log.stamp(time.time() + 60)
    handoff_at = log.stamp(time.time() + 120)
    stand_in(monkeypatch, Queue(
        [queue_job("job-1", "failed", name=name, step="check", ended_at=failed_at)],
        handoff={"path": "/notes/handoffs/x.md", "written_at": handoff_at}))

    found = lines()
    alone = next_step.next_line(name, "B1")["line"]

    assert " failed at " in alone
    assert found[:2] == ["rounds: you lead 1 open round.", f"{name}: {alone}"]
    assert not any(line.startswith("since ") for line in found)


def test_the_one_read_reaches_back_thirty_days_or_to_an_older_handoff():
    now = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)

    assert start_lines._read_from("2026-12-20T10:00:00Z", now) == "2026-11-23T12:00:00Z"
    assert start_lines._read_from("2026-10-01T00:00:00Z", now) == "2026-10-01T00:00:00Z"
    assert start_lines._read_from("not a time", now) == "2026-11-23T12:00:00Z"


def test_the_seats_handoff_and_these_lines_share_one_start_text(rounds_of, monkeypatch,
                                                                no_tender):
    turns = pytest.importorskip("moxi_turns.listeners")
    rounds_of("one", "two")
    stand_in(monkeypatch, Seats())
    ours = "\n".join(lines())
    pointer = ("Handoff waiting: /notes/handoffs/2026-12-21-lead-a.md (2026-12-21). Read it "
               "before other work, then run: moxi launcher handoff take "
               "/notes/handoffs/2026-12-21-lead-a.md")

    whole = turns.share_out([("launcher", pointer), ("rounds", ours)], 10_000)
    assert whole == pointer + "\n\n" + ours

    # Each answer that is longer than half the total is cut to its half, on a line.
    total = 2 * len(pointer)
    both = turns.share_out([("launcher", pointer), ("rounds", ours)], total)
    assert both == pointer + "\n\n" + ours

    short = turns.share_out([("launcher", pointer), ("rounds", ours)], 120)
    assert "[turns: launcher cut at " in short
    assert short.split("\n\n", 1)[1].startswith("rounds: you lead")


def test_the_settings_ship_eight_lines_and_five_rounds():
    found = own.load()

    assert (found["start_lines.max"], found["start_lines.rounds"]) == (8, 5)


# -- within their time ----------------------------------------------------------------------


#: The bound of an ask whose reads are held: long enough for the reads not held.
HELD_BOUND_S = 1.0


@pytest.fixture
def held(monkeypatch):
    """`held(value)`: a stand-in for a read that waits until the test ends, then gives
    `value` (called with the read's arguments where it is callable). The reads left
    running are let go and waited for before the test's stand-ins are taken away."""
    gate = threading.Event()

    def hold(value=None):
        def waiting(*args, **kwargs):
            gate.wait(60)
            return value(*args, **kwargs) if callable(value) else value
        return waiting

    yield hold
    gate.set()
    for worker in threading.enumerate():
        if worker.name == "rounds-start-lines":
            worker.join(60)


def _commissioned(git_repo, tmp_path, write_config, capsys, name="proj-a/a-round"):
    """`name`, a fix round of proj-a led by LEAD, with B1 commissioned and committed to."""
    from moxi import cli
    from moxi_rounds import commissioning

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    write_config(CHECKED)
    opening.open_round(name, description="a placeholder round", by="planner",
                       flow="fix", lead=LEAD)
    log.append(log.round_log(tmp_path / "notes" / "rounds" / name.split("/")[1]),
               "stage.declared", {"id": "B1", "repo": "proj-a", "branch": "work",
                                  "after": []}, by="planner")
    made = commissioning.commission(name, "B1", builder="coder", by="planner")
    type(git_repo)(made.worktree).commit("tool.py", "print('a tool')")
    capsys.readouterr()
    return name


def _indexed_step(name):
    [one] = [one for one in start_lines._led(LEAD, own.load())[0] if one.name == name]
    return one.step


@pytest.mark.parametrize("step", ["check", "finish"])
def test_an_open_build_being_checked_or_landing_not_read_in_time_gives_its_stage_alone(
        git_repo, tmp_path, write_config, capsys, monkeypatch, no_tender, held, step):
    from moxi_rounds import next_step

    name = _commissioned(git_repo, tmp_path, write_config, capsys)
    stand_in(monkeypatch, Seats([queue_job("job-1", "running", name=name, step=step)]))
    monkeypatch.setattr(next_step, "next_line", held({"line": "next: never shown"}))

    found = lines(bound_s=HELD_BOUND_S)

    # The index marks every open build's step as git's to say, so no state is printed,
    # and the short line says nothing of the queue.
    assert _indexed_step(name).get("git") is True
    assert found == ["rounds: you lead 1 open round.",
                     f"{name}: B1 not read in time (moxi rounds next {name})"]


def test_an_unmarked_step_not_read_in_time_gives_its_state_from_the_index(
        rounds_of, monkeypatch, no_tender, held):
    from moxi_rounds import next_step

    rounds_of("one")
    stand_in(monkeypatch, Seats())
    monkeypatch.setattr(next_step, "next_line", held({"line": "next: never shown"}))
    kept = _indexed_step("proj-a/one")

    found = lines(bound_s=HELD_BOUND_S)

    assert "git" not in kept and kept["step"] != "commission"
    assert found == ["rounds: you lead 1 open round.",
                     f"proj-a/one: next: {kept['step']} {kept['state']} (from the index)"]


def _led(step=None, *, name="proj-a/one", unreadable=False):
    return start_lines.Led(name, "/nowhere", step, is_open=True, unreadable=unreadable)


@pytest.mark.parametrize(("step", "still_open", "said"), [
    ({"step": "docket", "stage": None, "state": "ready"}, frozenset(),
     "proj-a/one: next: docket ready (from the index)"),
    ({"step": "render", "stage": "B2", "state": "ready"}, frozenset(),
     "proj-a/one: next: B2 render ready (from the index)"),
    ({"step": "build", "stage": "B3", "state": "waiting", "git": True}, frozenset(),
     "proj-a/one: B3 not read in time (moxi rounds next proj-a/one)"),
    ({"step": "ratify", "stage": None, "state": "waiting", "git": True}, frozenset(),
     "proj-a/one: not read in time (moxi rounds next proj-a/one)"),
    ({"step": "commission", "stage": "B6", "state": "ready"}, frozenset(),
     "proj-a/one: B6 not read in time (moxi rounds next proj-a/one)"),
    ({"step": "docket", "stage": None, "state": "waiting", "until": ["proj-b/x"]},
     frozenset({"proj-b/x"}), "proj-a/one: next: docket waiting (from the index)"),
    ({"step": "docket", "stage": None, "state": "waiting", "until": ["proj-b/x"]},
     frozenset(), "proj-a/one: not read in time (moxi rounds next proj-a/one)"),
    ({"step": None, "stage": None, "state": None, "until": ["proj-b/x"]}, frozenset(),
     "proj-a/one: not read in time (moxi rounds next proj-a/one)"),
    (None, frozenset(), "proj-a/one: not read in time (moxi rounds next proj-a/one)"),
])
def test_a_short_line_says_only_what_the_index_knows_to_be_so(step, still_open, said):
    assert start_lines._short(_led(step), still_open) == said


def test_a_short_line_of_a_round_whose_log_cant_be_read_says_so():
    assert start_lines._short(_led(unreadable=True), frozenset()) == (
        "rounds: proj-a/one unreadable")


def test_rounds_read_in_time_keep_their_full_line_in_their_place_beside_short_ones(
        rounds_of, monkeypatch, no_tender, held):
    from moxi_rounds import next_step

    rounds_of("one", "two", "three")
    stand_in(monkeypatch, Seats())
    late = held({"line": "next: never shown"})
    order = [one.name for one in start_lines._ordered(
        start_lines._led(LEAD, own.load())[0], [])]
    first = order[0]

    def first_in_time(name, stage=None, **kwargs):
        return {"line": f"next: read of {name}"} if name == first else late(name)

    monkeypatch.setattr(next_step, "next_line", first_in_time)

    found = lines(bound_s=HELD_BOUND_S)

    # The rounds are read one by one, so those after the held one keep their short line.
    assert found[0] == "rounds: you lead 3 open rounds."
    assert [line.split(":", 1)[0] for line in found[1:]] == order
    assert found[1] == f"{first}: next: read of {first}"
    assert all(line.endswith(" (from the index)") for line in found[2:])
    assert not any("not read in time" in line and line.startswith("rounds: ")
                   for line in found)


def test_a_late_landings_read_still_names_the_failed_job_and_says_it_is_late(
        rounds_of, monkeypatch, no_tender, held):
    from moxi_rounds import next_step

    rounds_of("one")
    now = log.stamp()
    real = log.read_round
    monkeypatch.setattr(next_step, "next_line", lambda name, *a, **k: {"line": "next: x"})
    stand_in(monkeypatch, Seats([queue_job("job-9", "failed", name="proj-a/one",
                                           ended_at=now)]))
    monkeypatch.setattr(log, "read_round", held(lambda path: [
        *real(path), {"type": "finish.done", "stage": "B2", "at": now}]))

    found = lines(bound_s=HELD_BOUND_S)

    assert found[-1] == ("in the last day: landings not read in time; failed job-9 "
                         "(proj-a/one B1 build)")


def test_a_late_queue_read_keeps_each_rounds_short_line_and_says_the_rest_is_late(
        rounds_of, monkeypatch, held):
    rounds_of("one")
    monkeypatch.setattr(start_lines, "_is_tender", lambda key: key == LEAD)
    stand_in(monkeypatch, Seats())
    monkeypatch.setattr(queue_read, "read", held(queue_read.Read(queue_read.READ)))
    kept = _indexed_step("proj-a/one")

    found = lines(bound_s=HELD_BOUND_S)

    assert found == [
        "queue: not read in time",
        "rounds: you lead 1 open round.",
        f"proj-a/one: next: {kept['step']} {kept['state']} (from the index)",
        "in the last day: not read in time"]


def test_an_index_not_read_in_time_says_so_in_one_line(rounds_of, monkeypatch, no_tender,
                                                        held):
    rounds_of("one")
    stand_in(monkeypatch, Seats())
    monkeypatch.setattr(start_lines, "_led", held(([], [], frozenset())))

    assert lines(bound_s=HELD_BOUND_S) == [
        f"rounds: not read in time (moxi rounds list --lead {LEAD})"]


def test_the_key_is_read_from_the_env_without_loading_comms(monkeypatch):
    def no_load(name, interface):
        raise AssertionError(f"{name} loaded for the key")

    monkeypatch.setattr(start_lines, "_load", no_load)

    assert start_lines._key(ENV) == LEAD
    assert start_lines._key({}) is None


def test_the_keys_variable_is_comms_own():
    from moxi import modules

    if not modules.available("comms"):
        pytest.skip("comms is not installed")
    found = modules.load("comms", interface=2)
    assert found.ok, found

    assert start_lines.COMMS_NAME_ENV == found.api.NAME_ENV


def test_the_index_is_read_beside_the_skip_read_not_after_it(rounds_of, monkeypatch,
                                                             no_tender, held):
    rounds_of("one")
    stand_in(monkeypatch, Seats())
    real = start_lines._led
    indexed = threading.Event()

    def led(key, settings):
        try:
            return real(key, settings)
        finally:
            indexed.set()

    def skipped(env):
        # The launch's skip read ends only once the index has been read.
        indexed.wait(60)
        return False

    monkeypatch.setattr(start_lines, "_led", led)
    monkeypatch.setattr(start_lines, "_skipped", skipped)

    found = lines(bound_s=HELD_BOUND_S)

    assert found[0] == "rounds: you lead 1 open round."
    assert found[1].startswith("proj-a/one: next: ")
    assert not any("not read in time" in line for line in found)


def test_a_skip_read_not_read_in_time_says_so_in_one_line(rounds_of, monkeypatch,
                                                          no_tender, held):
    rounds_of("one")
    stand_in(monkeypatch, Seats())
    monkeypatch.setattr(start_lines, "_skipped", held(value=False))

    assert lines(bound_s=HELD_BOUND_S) == [
        f"rounds: not read in time (moxi rounds list --lead {LEAD})"]


def test_a_tender_whose_handoff_is_not_read_in_time_is_told_the_queue_is_late(
        rounds_of, monkeypatch, held):
    rounds_of("one", lead="someone-else")
    monkeypatch.setattr(start_lines, "_is_tender", lambda key: key == LEAD)
    stand_in(monkeypatch, Seats())
    monkeypatch.setattr(start_lines, "_seat", held())

    assert lines(bound_s=HELD_BOUND_S) == ["queue: not read in time"]


def test_where_whether_the_key_is_the_tender_is_late_no_queue_line_is_given(
        rounds_of, monkeypatch, held):
    rounds_of("one", lead="someone-else")
    monkeypatch.setattr(start_lines, "_is_tender", held(value=True))
    stand_in(monkeypatch, Seats())

    assert lines(bound_s=HELD_BOUND_S) == []


def test_what_a_read_gives_after_the_ask_has_answered_is_dropped():
    reading = start_lines._Reading(ENV, "/work", None)
    assert reading._keep(key=LEAD)

    got = reading.close()

    assert not reading._keep(key="someone-else")
    assert got.key == LEAD and reading.close().key == LEAD


def test_the_process_ends_at_the_bound_with_a_read_still_running(tmp_path):
    # Every read stands in, so the child touches no home; one never ends by itself.
    script = textwrap.dedent("""
        import sys, time
        from moxi_rounds import start_lines as sl
        from moxi_rounds import queue_read
        sl._key = lambda env: "lead-a"
        sl._skipped = lambda env: False
        sl._is_tender = lambda key: False
        sl._seat = lambda key, cwd, tender: sl.Seat(key, "2026-12-20T10:00:00Z",
                                                    "since then", tender)
        step = {"step": "docket", "stage": None, "state": "ready"}
        sl._led = lambda key, settings: ([sl.Led("p/one", "/nowhere", step,
                                                 is_open=True)], [], frozenset())
        queue_read.read = lambda since: time.sleep(600)
        found = sl.lines({}, settings={"start_lines.max": 8, "start_lines.rounds": 5},
                         bound_s=0.5)
        print("\\n".join(found), flush=True)
    """)

    done = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True,
                          timeout=120, cwd=tmp_path, check=False)

    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines() == [
        "rounds: you lead 1 open round.",
        "p/one: next: docket ready (from the index)",
        "since then: failures not read in time"]
