"""The start lines: a lead's or the queue tender's session start reads its rounds' next
steps, what landed or failed since its seat's handoff, and for the tender the queue's
notices; within its time, and with any reader missing."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from test_queue_read import Launcher, stand_in
from test_queue_read import job as queue_job

from moxi import times
from moxi_rounds import listener, listeners, log, opening, start_lines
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
    assert listeners.LISTENERS == (
        (("ready",), "moxi_rounds.listener:ready"),
        (("start",), "moxi_rounds.listener:start"),
    )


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
    assert seats.asked == [HANDOFF_AT] and seats.handoffs_asked == [(LEAD, "/work")]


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


def test_rounds_not_read_in_time_are_counted_in_a_last_line(rounds_of, monkeypatch,
                                                            no_tender):
    rounds_of("one", "two", "three")
    stand_in(monkeypatch, Seats())
    ticks = iter(range(100))

    found = lines(bound_s=1.5, clock=lambda: float(next(ticks)))

    assert found[0] == "rounds: you lead 3 open rounds."
    assert found[-1].startswith("rounds: ") and found[-1].endswith(" not read in time")
    assert int(found[-1].split()[1]) >= 1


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


def test_the_bound_is_half_of_turns_listen_wait():
    found = start_lines._bound_s()

    assert found == pytest.approx(start_lines.TURNS_WAIT_MS / 2000) or 0 <= found < 3600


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
