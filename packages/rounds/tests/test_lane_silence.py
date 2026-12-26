"""A lane named ahead of this machine whose time to answer runs out between its read and
the next look at the clock: the check that then starts here says why the lane was passed
over. The clock is a fake one, moved by hand at that point; nothing sleeps."""

from __future__ import annotations

from contextlib import ExitStack

from moxi_rounds import check_line, check_places, checking, sending

WORDS = "lane first: first-test gave no answer from its check lock within 1 s"
#: How far the clock moves between the lane's read and the next look at it.
GAP_S = 0.25


def choice() -> check_places.Choice:
    return check_places.Choice(check_places.Fitting(("first", "here")))


class Clock:
    """One fake clock for the check and its lane, and a lane that never answers: its read
    gives None while its time lasts, the clock then moving past that time when `gap`."""

    def __init__(self, monkeypatch, *, gap: bool = True):
        self.now = 0.0
        self.gap = gap
        self.reads: list[float] = []
        clock = self

        class Poll:
            no_answer = WORDS

            def __init__(self, name, _machine, _request, *, say=None):
                self.name = name
                self.answer_by = None
                self.lane = {"host": "first-test", "connect_timeout_s": 1}

            def ask(self, now=None):
                self.answer_by = (clock.now if now is None else now) + 1.0

            def read(self, until):
                clock.now = max(clock.now, min(until, self.answer_by))
                clock.reads.append(clock.now)
                if clock.now >= self.answer_by:
                    self.close()
                    raise sending.Unreachable(self.name, WORDS, "fix")
                if clock.gap:
                    clock.gap = False
                    clock.now = self.answer_by + GAP_S
                return None

            def close(self):
                pass

        monkeypatch.setattr(checking, "_monotonic", lambda: self.now)
        monkeypatch.setattr(checking, "_sleep", lambda wait_s: setattr(
            self, "now", self.now + wait_s))
        monkeypatch.setattr(sending, "PollSession", Poll)


def fake_line(monkeypatch, tmp_path, *, free_at: float) -> tuple:
    """The line and this machine's place as fakes: a place is free here from `free_at`.
    The run made here."""
    result = (0, 0.0, tmp_path / "out", object(), {})
    ticket = tmp_path / "ticket.json"
    monkeypatch.setattr(checking, "_lane_request", lambda *_args, **_kwargs: (
        {}, [], {"host": "first-test", "connect_timeout_s": 1}))
    monkeypatch.setattr(checking, "_local_coordinated", lambda *_args, **_kwargs: (
        result if checking._monotonic() >= free_at else None))
    monkeypatch.setattr(check_line, "take", lambda *_args: ticket)
    monkeypatch.setattr(check_line, "rewrite_takes", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(check_line, "own_lanes", lambda *_args, **_kwargs: ("first",))
    monkeypatch.setattr(check_line, "tickets", lambda *_args: [])
    monkeypatch.setattr(check_line, "lane_owners", lambda *_args: {})
    monkeypatch.setattr(check_line, "_shared_state", lambda *_args: ())
    monkeypatch.setattr(check_line, "ticket_at", lambda *_args: None)
    monkeypatch.setattr(check_line, "release_lanes", lambda *_args: True)
    monkeypatch.setattr(check_line, "leave", lambda *_args: None)
    return result, ticket


def look(tmp_path, one: check_places.Choice) -> checking._Look:
    return checking._Look(unmet=[], worktree=tmp_path, scratch=tmp_path, argv=[],
                          timeout_s=1.0, lanes=one.lanes, choice=one)


def waited(monkeypatch, tmp_path, *, free_at: float = 0.0) -> tuple:
    """A plain wait in the line, `_coordinated_choose`: the choice and what was said."""
    Clock(monkeypatch)
    result, _ticket = fake_line(monkeypatch, tmp_path, free_at=free_at)
    one = choice()
    said: list[str] = []
    held = checking._Held(name="p/r", step="check", say=said.append)
    with ExitStack() as keep:
        assert checking._coordinated_choose(
            look(tmp_path, one), "fix", held=held, keep=keep, settings={},
            initial_why=[], one_cycle=False) == result
    return one, said


def test_a_wait_that_starts_here_as_the_lane_runs_out_between_read_and_look_says_why(
        monkeypatch, tmp_path):
    one, said = waited(monkeypatch, tmp_path)

    assert one.passed_over("here") == (check_places.PassedOver("first", WORDS),)
    assert sum(WORDS in line for line in said) == 1


def test_the_lane_read_a_moment_later_as_no_place_is_free_here_is_said_once(
        monkeypatch, tmp_path):
    one, said = waited(monkeypatch, tmp_path, free_at=2.0)

    assert one.passed_over("here") == (check_places.PassedOver("first", WORDS),)
    assert sum(WORDS in line for line in said) == 1


def test_one_no_wait_cycle_that_starts_here_as_the_lane_runs_out_says_why(
        monkeypatch, tmp_path):
    """The lane's time to answer is the one it was given when a wait of the same command
    asked it, before the check left that wait."""
    clock = Clock(monkeypatch)
    result, ticket = fake_line(monkeypatch, tmp_path, free_at=0.0)
    one = choice()
    one.asked("first", 1.0)
    why: list[str] = []
    held = checking._Held(name="p/r", step="check", wait=False)

    with ExitStack() as keep:
        assert checking._coordinated_once(
            look(tmp_path, one), "fix", held=held, keep=keep, settings={}, mine=[ticket],
            output=None, why=why, say=lambda _line: None,
            on_wait=lambda *_args: None, on_taken=lambda _taken: None) == result
    assert clock.reads == [0.5]
    assert one.passed_over("here") == (check_places.PassedOver("first", WORDS),)


def test_a_lane_in_its_time_holds_this_machine_back_and_one_heard_keeps_its_reason():
    one = check_places.Choice(check_places.Fitting(("first", "second", "here", "third")))
    for lane in ("first", "second", "third"):
        one.if_silent(lane, f"{lane} gave no answer")
        one.asked(lane, 1.0)
    one.said("second", "busy")

    assert one.let_pass(0.9) == {}
    assert one.takes(0.9) == ("first", "second", "third")
    assert one.let_pass(1.0) == {"first": "first gave no answer"}
    assert one.takes(1.0) == ("first", "second", "here", "third")
    assert [(over.place, over.why) for over in one.passed_over()] == [
        ("first", "first gave no answer"), ("second", "busy")]
    assert one.let_pass(2.0) == {}
